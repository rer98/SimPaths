/* (C) Copyright 2026, by Ross Richardson
 * Confirmed UK user-data startup, candidate uploads and isolated preparation.
 * @author ross richardson
 */
package simpaths.experiment;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.function.Consumer;
import org.apache.poi.ss.usermodel.*;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import microsim.web.SimulationServer;
import microsim.web.server.*;
import simpaths.data.Parameters;
import simpaths.model.enums.Country;

public final class SimPathsUserDataStartup implements WebStartupProvider {
    static final String ECONOMIC = "model_parameters/economic_time_series.xlsx";
    static final List<String> PREPARATION_WORKBOOKS = List.of("economic_time_series.xlsx");
    private static final List<String> PARAMETER_FOLDERS = List.of("model_parameters", "projections",
            "alignment_files", "regression_files", "scenario");
    // The public upload paths are also used by earlier SingleRun and MultiRun clients.
    private static final String POLICY_UPLOAD = "EUROMODoutput/";
    private static final String WORKBOOK_NAMES = String.join(" and ", PREPARATION_WORKBOOKS);
    private static SimPathsUserDataStartup current;
    private final Path input, workspace, uploads;
    private Integer exampleYear;
    private static final String POLICY_FILENAME = "[A-Za-z0-9_-]+\\.txt";
    private List<String> bundledPolicyFiles = List.of();
    private Path suppliedWorkbooks;
    private static final String GUIDE = "FILE_DESCRIPTIONS.md";
    private String inputGuide;
    private boolean ready;
    private SimPathsPreparedDefaults preparedDefaults;
    private boolean interactive;
    private SimPathsPreparedDonors previousInputs;

    static void attach(simpaths.model.SimPathsModel model) {
        if (current == null) return;
        // The server can construct the model before the user confirms startup.
        model.setUserDataPreparation(() -> {
            var defaults = current.preparedDefaults;
            if (!current.ready || defaults == null) return null;
            if (defaults.lookupAvailable()) model.enablePreparedDonorLookup();
            return defaults.sampleFor(model, current.input, current.workspace);
        });
    }

    private int preparedYear;
    private Map<String, String> approvedFiles;
    public SimPathsUserDataStartup() { this(Path.of("input"), Path.of(".simpaths-startup")); }
    SimPathsUserDataStartup(Path input, Path workspace) {
        this.input = input.toAbsolutePath().normalize();
        this.workspace = workspace.toAbsolutePath().normalize();
        uploads = this.workspace.resolve("uploads");
    }
    static String readOnlyReason(String path, microsim.input.InputEditingPolicy.State state) {
        if (GUIDE.equals(path)) return "Documentation supplied with the model.";
        if (path.startsWith("InitialPopulations/") || path.startsWith("UKMOD/UKMODoutput/")
                || Set.of("input.mv.db", "tax_donor_population_UK.csv", "UKMOD/UKMODpolicySchedule.xlsx",
                        "DatabaseCountryYear.xlsx", ECONOMIC).contains(path))
            return state.buildStarted() ? "Dataset configuration is locked for this session. Start a new session to change it."
                    : "Use startup configuration to supply and prepare these inputs.";
        return null;
    }
    public static void requireReady() {
        if (current == null) throw new IllegalArgumentException("Complete user-data startup before Build");
        try { current.validateBuild(); }
        catch (Exception e) { throw new IllegalArgumentException(e.getMessage(), e); }
    }
    // Only the interactive launcher takes a copy, before Input Files or preparation can
    // change any active workbook. MultiRun supplies its own inputs for each preparation.
    void initialiseExamples() throws IOException {
        interactive = true;
        Path guide = input.resolve(GUIDE);
        if (Files.isRegularFile(guide, LinkOption.NOFOLLOW_LINKS)) {
            try (var stream = Files.newInputStream(guide, LinkOption.NOFOLLOW_LINKS)) {
                byte[] text = stream.readNBytes(65537);
                if (text.length <= 65536) inputGuide = new String(text, java.nio.charset.StandardCharsets.UTF_8);
            } catch (IOException ignored) {
                // Optional guidance must never block model startup.
            }
        }
        // The UKMOD files can be used with a different survey and survey year.
        Path training = input.resolve("UKMOD/UKMODoutput/training");
        if (Files.isDirectory(training, LinkOption.NOFOLLOW_LINKS)) {
            try (var files = Files.list(training)) {
                bundledPolicyFiles = files.filter(f -> Files.isRegularFile(f, LinkOption.NOFOLLOW_LINKS))
                        .map(f -> f.getFileName().toString()).filter(name -> name.matches(POLICY_FILENAME))
                        .sorted().toList();
            }
        }
        // The UKMOD training metadata still says 2019 in the 2021 survey release.
        // Derive the example year from the single public training survey instead.
        Path surveys = input.resolve("InitialPopulations/training");
        if (!Files.isDirectory(surveys, LinkOption.NOFOLLOW_LINKS)) return;
        var pattern = java.util.regex.Pattern.compile("training_population_initial_UK_([0-9]{4})[.]csv");
        try (var paths = Files.list(surveys)) {
            var years = paths.filter(p -> Files.isRegularFile(p, LinkOption.NOFOLLOW_LINKS))
                    .map(p -> pattern.matcher(p.getFileName().toString()))
                    .filter(java.util.regex.Matcher::matches).map(m -> Integer.parseInt(m.group(1))).toList();
            if (years.size() != 1 || years.getFirst() < Parameters.getMinStartYear()
                    || years.getFirst() > Parameters.getMaxStartYear()) return;
            exampleYear = years.getFirst();
        }
        Files.createDirectories(workspace);
        suppliedWorkbooks = Files.createTempDirectory(workspace, "supplied-");
        for (var entry : parameterWorkbooks(input).entrySet())
        {
            Path target = suppliedWorkbooks.resolve(entry.getKey());
            Files.createDirectories(target.getParent());
            Files.copy(entry.getValue(), target);
        }
    }

    @Override public Path originalWorkbook(String path) {
        if (suppliedWorkbooks == null || !parameterPath(path) || ECONOMIC.equals(path)) return null;
        Path original = suppliedWorkbooks.resolve(path);
        return Files.isRegularFile(original, LinkOption.NOFOLLOW_LINKS) ? original : null;
    }

    // Include preparation workbooks as well as those editable through Input Files.
    boolean workbooksModified() {
        try {
            var active = parameterWorkbooks(input);
            var originals = parameterWorkbooks(suppliedWorkbooks);
            if (!active.keySet().equals(originals.keySet())) return true;
            for (var entry : originals.entrySet())
                if (Files.mismatch(entry.getValue(), active.get(entry.getKey())) != -1) return true;
            return false;
        } catch (IOException | UncheckedIOException unavailable) {
            return true; // Ask before restoring if the current files cannot be compared.
        }
    }

    private static Map<String,Object> sourceField(String id, String label, String upload, String supplied) {
        var options = new ArrayList<Map<String,String>>();
        options.add(Map.of("value","uploads", "label",upload));
        if (supplied != null) options.add(Map.of("value","examples", "label",supplied));
        if (supplied != null && id.equals("ukmodSource"))
            options.add(Map.of("value","mixed", "label","Supplied training files and my uploads"));
        return Map.of("id",id, "label",label, "type","select", "value","uploads", "options",options);
    }

    @Override public Map<String, Object> describe() {
        var rows = exampleSchedule();
        var year = new LinkedHashMap<String,Object>(Map.of(
                "id", "year", "label", "Start year (must match the population file)", "type", "number",
                "value", exampleYear == null ? "" : exampleYear.toString(),
                "min", Parameters.getMinStartYear(), "max", Parameters.getMaxStartYear()));
        if (exampleYear != null)
            year.put("fixedWhen", Map.of("field","populationSource", "value","examples"));
        var definition = new LinkedHashMap<String,Object>(Map.of(
                "title", "Configure SimPaths UK with your data",
                "description", "Choose the starting population and UKMOD files independently. "
                        + "If you wish to upload your own UKMOD output files, first generate them by running UKMOD separately from SimPaths. "
                        + "Dataset choices are locked after the first Build.",
                "choices", List.of(), "fields", List.of(
                        sourceField("populationSource", "Starting population", "Upload my own population",
                                exampleYear == null ? null : "Supplied training population (" + exampleYear + ")"),
                        year,
                        sourceField("ukmodSource", "UKMOD output files", "Upload my own UKMOD files",
                                !bundledPolicyFiles.isEmpty() ? "Supplied training files" : null)),
                "uploads", List.of(Map.of("id", "population", "label", "Starting-population CSV", "prefix", "InitialPopulations/", "accept", ".csv",
                                "showWhen", Map.of("field","populationSource", "value","uploads")),
                        Map.of("id", "donors", "label", "UKMOD files to upload", "prefix", POLICY_UPLOAD, "accept", ".txt",
                                "showWhen", Map.of("field","ukmodSource", "value","uploads", "also","mixed")),
                        Map.of("id", "workbooks", "label", "Optional preparation workbooks — " + WORKBOOK_NAMES,
                                "prefix", "", "accept", ".xlsx", "filenames", PREPARATION_WORKBOOKS)),
                "candidateFiles", candidateNames(), "table", Map.of(
                        "id", "schedule", "title", "Policy schedule",
                        "exampleWhen", Map.of("field","ukmodSource", "value","examples", "also","mixed"),
                        "description", "Use each filename, policy start year and UKMOD system year only once. Include a file for the model’s base price year (system year "
                                + Parameters.BASE_PRICE_YEAR + "). SimPaths uses the first policy for earlier years and the last policy until the simulation ends. "
                                + "For example, to switch to the 2026 system in 2028, enter 2028 as the start year and 2026 as the system year.",
                        "columns", List.of(Map.of("label","Filename","type","text", "bundledFiles",bundledPolicyFiles),
                                Map.of("label","Policy start year","type","number","help",
                                        "When to start applying this policy. It stays in effect until the next policy starts. Leave blank to omit this row."),
                                Map.of("label","UKMOD system year","type","number","help",
                                        "Year used in UKMOD to generate this file. SimPaths uses it to adjust monetary amounts for inflation."),
                                Map.of("label","Description","type","text")),
                        "addLabel", "Add policy", "exampleLabel", "Use bundled example schedule", "exampleRows", rows)));
        if (inputGuide != null) definition.put("inputGuide", inputGuide);
        if (exampleYear != null && !bundledPolicyFiles.isEmpty() && !rows.isEmpty()) {
            // Avoid reading workbooks on every poll during preparation.
            if (ready) definition.put("workbooksModified", workbooksModified());
            definition.put("defaults", Map.of("populationSource", "examples", "ukmodSource", "examples", "year", exampleYear.toString(), "useSuppliedWorkbooks", true));
            definition.put("description", definition.get("description")
                    + " “Use defaults” selects both training inputs, the supplied schedule and the original workbooks.");
        }
        return definition;
    }
    private List<String> candidateNames() {
        if (!Files.isDirectory(uploads)) return List.of();
        try (var files = Files.walk(uploads)) {
            return files.filter(Files::isRegularFile).map(p -> uploads.relativize(p).toString()).sorted().toList();
        } catch (IOException e) { throw new UncheckedIOException(e); }
    }
    private List<List<String>> exampleSchedule() {
        try (var stream = Files.newInputStream(input.resolve("UKMOD/UKMODoutput/training/UKMODpolicySchedule.xlsx"));
             var book = WorkbookFactory.create(stream)) {
            var rows = new ArrayList<List<String>>(); var format = new DataFormatter(Locale.UK);
            Sheet sheet = book.getSheet("UK");
            for (int i=1; i<=sheet.getLastRowNum(); i++) {
                Row row = sheet.getRow(i); if (row == null) continue;
                var cells = new ArrayList<String>();
                for (int j=0;j<4;j++) cells.add(format.formatCellValue(row.getCell(j)));
                if (!cells.getFirst().isBlank()) rows.add(cells);
            }
            return rows;
        } catch (Exception e) { return List.of(); }
    }
    @Override public void upload(String path, InputStream body) throws Exception {
        if (path == null || path.isBlank()) throw new IllegalArgumentException("Choose a file to upload.");
        java.util.function.Consumer<Path> validate;
        long limit = UploadLimits.FILE_BYTES;
        if (path.startsWith("InitialPopulations/")) {
            if (!path.matches("InitialPopulations/population_initial_UK_[0-9]{4}\\.csv"))
                throw new IllegalArgumentException("Starting population: choose population_initial_UK_YEAR.csv with a four-digit year.");
            validate = SimPathsUserDataStartup::validatePopulationHeader;
        } else if (path.startsWith(POLICY_UPLOAD)) {
            if (!path.matches("EUROMODoutput/[A-Za-z0-9_-]{1,160}\\.txt"))
                throw new IllegalArgumentException("UKMOD: choose a .txt file with only letters, digits, underscores or hyphens before the extension.");
            validate = file -> validatePolicyHeader(file, path.substring(POLICY_UPLOAD.length()));
        } else {
            if (!PREPARATION_WORKBOOKS.contains(path) || !Files.isRegularFile(input.resolve(ECONOMIC), LinkOption.NOFOLLOW_LINKS))
                throw new IllegalArgumentException("Startup workbooks: choose " + String.join(" or ", PREPARATION_WORKBOOKS)
                        + ". Use Input Files for other model parameters and the policy schedule table for policies.");
            limit = WorkbookBudget.MAX_FILE_BYTES;
            validate = file -> validateWorkbook(file, path);
        }
        StartupUploads.store(uploads, path, body, limit, 2L<<30, 1L<<30, validate);
        ready = false;
    }
    @Override public void discardUploads() throws Exception {
        SimPathsUserDataPreparation.deleteTree(uploads); ready = false;
    }
    // Checkbox-only entry points are deliberately unsupported by this provider.
    @Override public Map<String,Object> review(Map<String,Boolean> choices) { throw new IllegalArgumentException("Expected user-data configuration"); }
    @Override public void prepare(Map<String,Boolean> choices, Consumer<String> progress) { throw new IllegalArgumentException("Expected user-data configuration"); }
    private int year(Map<String,Object> request) {
        int year;
        try { year = Integer.parseInt(request.get("year").toString()); }
        catch (Exception e) { throw new IllegalArgumentException("Choose an integer start year"); }
        Parameters.validateStartYear(year);
        if (year > Parameters.getMaxStartYear())
            throw new IllegalArgumentException("Choose a starting population through " + Parameters.getMaxStartYear());
        return year;
    }
    List<List<String>> schedule(Map<String,Object> request) {
        if (!(request.get("schedule") instanceof List<?> supplied) || supplied.isEmpty() || supplied.size()>100)
            throw new IllegalArgumentException("Add at least one policy (maximum 100)");
        var result = new ArrayList<List<String>>();
        var names = new HashMap<String,Integer>();
        var starts = new HashMap<Integer,Integer>();
        var systems = new HashMap<Integer,Integer>();
        int number = 0;
        for (Object object : supplied) {
            number++;
            if (!(object instanceof List<?> cells) || cells.size()!=4) throw new IllegalArgumentException("Expected four policy columns");
            var row = cells.stream().map(v -> Objects.toString(v, "").trim()).toList();
            if (row.get(1).isBlank()) continue; // desktop: blank start year omits the policy
            String name = row.getFirst();
            if (!name.matches(POLICY_FILENAME)) throw new IllegalArgumentException("Select a valid UKMOD .txt filename");
            // SimPaths 2026.12.24 splits on the regex ".txt". An earlier match would select another file.
            if (name.indexOf("txt", 1) != name.length() - 3)
                throw new IllegalArgumentException("The model would misread the UKMOD filename in row " + number
                        + ". Please rename the file to avoid ‘txt’ within its name. Keep the .txt extension.");
            try {
                int start = Integer.parseInt(row.get(1)), system = Integer.parseInt(row.get(2));
                if (start < 1900 || start > 2500 || system < 1900 || system > 2500)
                    throw new IllegalArgumentException("Policy years must be between 1900 and 2500");
                uniquePolicyValue(names, name, number, "filename. Use each filename only once per schedule.");
                uniquePolicyValue(starts, start, number, "policy start year. Use each policy start year only once per schedule.");
                uniquePolicyValue(systems, system, number,
                        "UKMOD system year. Compare reforms in separate schedules and keep the original system year.");
            } catch (NumberFormatException e) { throw new IllegalArgumentException("Enter integer policy start and system years"); }
            if (row.get(3).length()>1000) throw new IllegalArgumentException("Policy description is too long");
            result.add(row);
        }
        if (result.isEmpty()) throw new IllegalArgumentException("At least one policy needs a start year");
        if (!systems.containsKey(Parameters.BASE_PRICE_YEAR))
            throw new IllegalArgumentException("Include an active policy with UKMOD system year " + Parameters.BASE_PRICE_YEAR
                    + " for base prices. Its policy start year can be different.");
        return List.copyOf(result);
    }
    private static <T> void uniquePolicyValue(Map<T,Integer> seen, T value, int row, String explanation) {
        Integer first = seen.putIfAbsent(value, row);
        if (first != null)
            throw new IllegalArgumentException("Policy rows " + first + " and " + row + " use the same " + explanation);
    }
    static boolean parameterPath(String path) {
        if (path.equalsIgnoreCase("scenario/scenario_CPI.xlsx")) return false;
        int split = path.indexOf('/');
        return split > 0 && PARAMETER_FOLDERS.contains(path.substring(0, split))
                && path.substring(split+1).matches("[A-Za-z0-9_.-]+\\.xlsx?");
    }

    static Map<String,Path> parameterWorkbooks(Path directory) throws IOException {
        var files = new TreeMap<String,Path>();
        for (String folder : PARAMETER_FOLDERS) {
            Path dir = directory.resolve(folder);
            if (Files.notExists(dir, LinkOption.NOFOLLOW_LINKS)) continue;
            if (!Files.isDirectory(dir, LinkOption.NOFOLLOW_LINKS))
                throw new IOException("Invalid workbook directory " + folder);
            try (var stream = Files.list(dir)) {
                for (Path file : stream.toList()) {
                    String name = folder + "/" + file.getFileName();
                    if (!parameterPath(name)) continue;
                    if (!Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS))
                        throw new IllegalArgumentException("Invalid workbook " + name);
                    files.put(name, file);
                }
            }
        }
        return files;
    }
    // MultiRun shares this provider and records source=uploads in its dataset receipts.
    // Keep its request format and reject ambiguous mixtures of the two formats.
    private static Map<String,Object> independentSources(Map<String,Object> request) {
        if (!request.containsKey("source")) return request;
        if (!"uploads".equals(request.get("source")) || request.containsKey("populationSource")
                || request.containsKey("ukmodSource")) throw new IllegalArgumentException("Invalid input sources");
        var split = new HashMap<>(request);
        split.remove("source");
        split.put("populationSource","uploads");
        split.put("ukmodSource","uploads");
        return split;
    }

    private static boolean supplied(Map<String,Object> request, String field) {
        Object value = request.get(field);
        if ("examples".equals(value)) return true;
        if ("uploads".equals(value)) return false;
        throw new IllegalArgumentException("Choose a source for both the starting population and UKMOD files");
    }

    // A prepared dataset has one destination per filename. Never resolve collisions
    // by search order or fall back to another source when a selected file is absent.
    private Map<String,String> policySources(Map<String,Object> request, List<List<String>> rows) {
        boolean mixed = "mixed".equals(request.get("ukmodSource"));
        if (mixed && !(request.get("policySources") instanceof Map))
            throw new IllegalArgumentException("Select a source for every UKMOD file.");
        if (!mixed && request.containsKey("policySources"))
            throw new IllegalArgumentException("Per-file UKMOD choices require both sources.");
        var selected = mixed ? (Map<?,?>) request.get("policySources") : Map.of();
        if ((mixed || supplied(request,"ukmodSource")) && bundledPolicyFiles.isEmpty())
            throw new IllegalArgumentException("Supplied UKMOD files unavailable");
        var sources = new LinkedHashMap<String,String>();
        for (var row : rows) {
            String name = row.getFirst();
            Object source = mixed ? selected.get(name) : request.get("ukmodSource");
            if (!"examples".equals(source) && !"uploads".equals(source))
                throw new IllegalArgumentException("Choose the UKMOD source for " + name + ".");
            if ("examples".equals(source) && !bundledPolicyFiles.contains(name))
                throw new IllegalArgumentException(name + " is not a supplied UKMOD file.");
            sources.put(name, (String) source);
        }
        if (mixed && !selected.keySet().equals(sources.keySet()))
            throw new IllegalArgumentException("Only choose sources for UKMOD files used by the schedule.");
        return sources;
    }

    Map<String,Path> selectedFiles(Map<String,Object> request) throws IOException {
        var rows = schedule(request);
        return selectedFiles(request, rows, policySources(request, rows));
    }

    private Map<String,Path> selectedFiles(Map<String,Object> request, List<List<String>> rows,
            Map<String,String> sources) throws IOException {
        int year = year(request);
        boolean bundledPopulation = supplied(request,"populationSource");
        if (bundledPopulation && exampleYear == null) throw new IllegalArgumentException("Bundled population unavailable");
        if (bundledPopulation && year != exampleYear) throw new IllegalArgumentException("Bundled population examples are for "+exampleYear);
        boolean restore = Boolean.TRUE.equals(request.get("useSuppliedWorkbooks"));
        if (restore && suppliedWorkbooks == null) throw new IllegalArgumentException("Original workbooks unavailable");
        var files = parameterWorkbooks(restore ? suppliedWorkbooks : input);
        // Parameter uploads override defaults in every mode; example selection never replaces uploaded files in place.
        for (String name : candidateNames()) if (PREPARATION_WORKBOOKS.contains(name)) files.put(ECONOMIC, uploads.resolve(name));
        String pop = "population_initial_UK_"+year+".csv";
        files.put("InitialPopulations/"+pop, bundledPopulation ? input.resolve("InitialPopulations/training/training_"+pop) : uploads.resolve("InitialPopulations/"+pop));
        sources.forEach((name, source) -> files.put("UKMOD/UKMODoutput/" + name, "examples".equals(source)
                ? input.resolve("UKMOD/UKMODoutput/training/" + name) : uploads.resolve(POLICY_UPLOAD + name)));
        for (var e : files.entrySet()) if (!Files.isRegularFile(e.getValue(), LinkOption.NOFOLLOW_LINKS)) {
            if (e.getKey().startsWith("InitialPopulations/"))
                throw new IllegalArgumentException("Starting population: missing " + pop + ". Check the selected source and start year.");
            if (e.getKey().startsWith("UKMOD/UKMODoutput/"))
                throw new IllegalArgumentException("UKMOD: " + e.getValue().getFileName() + " is missing from the selected source. Check the schedule.");
            throw new IllegalArgumentException("Missing parameter workbook: " + e.getKey());
        }
        validatePopulationHeader(files.get("InitialPopulations/"+pop));
        var policies = new ArrayList<>(rows);
        policies.sort(Comparator.comparingInt(row -> Integer.parseInt(row.get(1))));
        long policyBytes = 0;
        for (var row : policies) {
            Path file = files.get("UKMOD/UKMODoutput/" + row.getFirst());
            policyBytes += Files.size(file);
            if (policyBytes > SimPathsWebInputBudget.POLICY_BYTES)
                throw new IllegalArgumentException("Selected policies exceed the 4 GiB preparation-work budget, including reused files.");
            validatePolicyHeader(file, row.getFirst());
        }
        return files;
    }
    private static void validatePolicyHeader(Path file, String name) {
        try {
            var header = SimPathsWebInputBudget.header(file, '\t');
            if (!header.containsAll(Arrays.asList(Parameters.DONOR_POLICY_VARIABLES)))
                throw new IllegalArgumentException("UKMOD file " + name + " must contain the required tab-separated policy columns.");
        } catch (IOException e) {
            throw new IllegalArgumentException("Cannot read the UKMOD header in " + name + ".", e);
        }
    }

    private static void validateWorkbook(Path file, String name) {
        // WorkbookBudget has already checked the archive. Read sheet names without loading the data cells.
        String required = "inflation";
        try (var pkg = org.apache.poi.openxml4j.opc.OPCPackage.open(file.toFile(),
                org.apache.poi.openxml4j.opc.PackageAccess.READ)) {
            var sheets = (org.apache.poi.xssf.eventusermodel.XSSFReader.SheetIterator)
                    new org.apache.poi.xssf.eventusermodel.XSSFReader(pkg).getSheetsData();
            while (sheets.hasNext()) {
                try (var sheet = sheets.next()) {
                    if (required.equalsIgnoreCase(sheets.getSheetName())) return;
                }
            }
        } catch (Exception e) {
            throw new IllegalArgumentException("Choose a readable Excel workbook for " + name + ".", e);
        }
        throw new IllegalArgumentException(name + " must contain the " + required + " worksheet.");
    }

    private static void validatePopulationHeader(Path path) {
        var required = new TreeSet<String>(String.CASE_INSENSITIVE_ORDER);
        required.addAll(Arrays.asList(Parameters.PERSON_VARIABLES_INITIAL));
        required.addAll(Arrays.asList(Parameters.BENEFIT_UNIT_VARIABLES_INITIAL));
        required.addAll(Arrays.asList(Parameters.HOUSEHOLD_VARIABLES_INITIAL));
        try (var rows = new microsim.web.server.CsvRecordReader(Files.newBufferedReader(path), ',', 1024*1024, 65536, 2048)) {
            var header = rows.readRecord();
            if (header == null) throw new IOException("Empty CSV");
            for (String name : header) required.remove(name);
        } catch (IOException e) { throw new IllegalArgumentException("Cannot read starting-population CSV header within input limits"); }
        if (!required.isEmpty()) throw new IllegalArgumentException("Starting-population CSV is missing required columns: " + String.join(", ", required));
    }
    static Map<String,String> versions(Map<String,Path> files) throws IOException {
        var result = new TreeMap<String,String>();
        for (var e : files.entrySet()) result.put(e.getKey(), Files.size(e.getValue())+":"+Files.getLastModifiedTime(e.getValue()));
        return result;
    }
    @Override public Map<String,Object> reviewRequest(Map<String,Object> request) throws Exception {
        request = independentSources(request);
        var keys = new HashSet<>(request.keySet());
        if (keys.remove("useSuppliedWorkbooks") &&
                (suppliedWorkbooks == null || !(request.get("useSuppliedWorkbooks") instanceof Boolean)))
            throw new IllegalArgumentException("Invalid workbook selection");
        boolean mixed = "mixed".equals(request.get("ukmodSource"));
        if (mixed) keys.remove("policySources");
        if (!keys.equals(Set.of("populationSource","ukmodSource","year","schedule")))
            throw new IllegalArgumentException("Unexpected startup fields");
        var rows = schedule(request);
        var sources = policySources(request, rows);
        var files = selectedFiles(request, rows, sources);
        var review = new LinkedHashMap<String,Object>(Map.of("warnings", List.of("Click Continue to prepare the selected UK population and tax/benefit donor data. After successful validation, this will replace the active input database, generated donor CSV, selected inputs and policy schedule.",
                Boolean.TRUE.equals(request.get("useSuppliedWorkbooks"))
                        ? "Preparation will restore the original parameter workbooks, with any newly uploaded replacements."
                        : "Preparation will use the active parameter workbooks, with any uploaded replacements.",
                "Starting population (" + year(request) + ") — " + (supplied(request,"populationSource")
                        ? "supplied training population." : "your uploaded CSV."),
                mixed ? "Check the source shown beside each UKMOD filename."
                        : "UKMOD output files — " + (supplied(request,"ukmodSource")
                                ? "supplied training files." : "your uploaded files."),
                "If inputs are missing or invalid, preparation cannot complete and Build remains unavailable. Correct the inputs and review your selections again."),
                "schedule", rows, "files", versions(files), "year", year(request), "populationSource", request.get("populationSource"),
                "ukmodSource", request.get("ukmodSource")));
        if (mixed) review.put("policySources", Map.copyOf(sources));
        return review;
    }
    Map<String,Object> defaultsRequest() throws IOException {
        if (exampleYear == null || bundledPolicyFiles.isEmpty()) throw new IOException("Public UK inputs unavailable");
        return Map.of("populationSource", "examples", "ukmodSource", "examples", "year", exampleYear.toString(),
                "useSuppliedWorkbooks", true, "schedule", exampleSchedule());
    }
    boolean defaultsRequested(Map<String,Object> request) {
        // Compare the effective inputs after applying workbook choices and replacements.
        // Never substitute public defaults for a user-supplied population or UKMOD files.
        return supplied(request,"populationSource") && !"mixed".equals(request.get("ukmodSource"))
                && supplied(request,"ukmodSource");
    }
    @Override public void prepareRequest(Map<String,Object> request, Consumer<String> progress) throws Exception {
        request = independentSources(request);
        ready = false;
        var rows = schedule(request);
        var files = selectedFiles(request, rows, policySources(request, rows));
        int year = year(request);
        preparedDefaults = null;
        var image = interactive ? SimPathsPreparedDefaults.forModel() : null;
        var candidate = defaultsRequested(request) && image != null && image.year() == year ? image : null;
        preparedDefaults = SimPathsUserDataPreparation.run(input, workspace, files, rows, year, progress, candidate,
                previousInputs, image == null ? null : image.donors());
        // MultiRun prepares independent datasets and never retains a session receipt.
        if (interactive) previousInputs = SimPathsPreparedDonors.installed(input, year, rows, preparedDefaults);
        preparedYear = year;
        approvedFiles = versions(datasetFiles());
        Parameters.setTrainingFlag(false);
        SimPathsStart.configureWeb(SimPathsStartupConfig.userData(year, rows));
        ready = true;
    }
    private Map<String,Path> datasetFiles() throws IOException {
        var files = new TreeMap<String,Path>();
        for (String name : List.of("input.mv.db", "UKMOD/UKMODpolicySchedule.xlsx", ECONOMIC, "tax_donor_population_UK.csv", "DatabaseCountryYear.xlsx")) {
            Path p = input.resolve(name); if (Files.exists(p)) files.put(name,p);
        }
        for (String dir : List.of("InitialPopulations","UKMOD/UKMODoutput")) {
            try (var paths = Files.list(input.resolve(dir))) { paths.filter(Files::isRegularFile).forEach(p -> files.put(input.relativize(p).toString(),p)); }
        }
        return files;
    }
    @Override public void validateBuild() throws Exception {
        if (!ready) throw new IllegalArgumentException("Complete user-data preparation before Build");
        if (Parameters.trainingFlag) throw new IllegalArgumentException("User-data sessions must not enter training mode");
        if (!approvedFiles.equals(versions(datasetFiles()))) throw new IllegalArgumentException("Prepared dataset changed. Use startup preparation before the first Build, or start a new session afterwards.");
        SimPathsSetupService.verifyDatabase(input.resolve("input"), Country.UK, preparedYear);
    }
    static void writeSchedule(Path target, List<List<String>> rows) throws IOException {
        Files.createDirectories(target.toAbsolutePath().getParent());
        try (var book = new XSSFWorkbook()) {
            var sheet = book.createSheet("UK");
            String[] headings = {Parameters.UKMODpolicyScheduleHeadingFilename, Parameters.UKMODpolicyScheduleHeadingScenarioYearBegins,
                    Parameters.UKMODpolicyScheduleHeadingScenarioSystemYear, Parameters.UKMODpolicySchedulePlanHeadingDescription};
            var header = sheet.createRow(0); for (int j=0;j<4;j++) header.createCell(j).setCellValue(headings[j]);
            for (int i=0;i<rows.size();i++) { var row = sheet.createRow(i+1); for (int j=0;j<4;j++) row.createCell(j).setCellValue(rows.get(i).get(j)); }
            try (var out = Files.newOutputStream(target)) { book.write(out); }
        }
    }
    public static void main(String[] args) throws IOException {
        Parameters.setTrainingFlag(false);
        current = new SimPathsUserDataStartup();
        current.initialiseExamples();
        SimPathsStart.configureWeb(SimPathsStartupConfig.userData(
                current.exampleYear == null ? Parameters.getMaxStartYear() : current.exampleYear));
        SimPathsSetupService.registerConverters();
        SimulationServer.setStartupProvider(current);
        SimPathsVisualiser.startServer();
    }
}
