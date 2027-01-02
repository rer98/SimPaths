/* (C) Copyright 2026, by Ross Richardson
 * Isolated preparation worker and reversible installation of validated UK inputs.
 * @author ross richardson
 */
package simpaths.experiment;

import microsim.web.server.StartupErrors;
import java.io.*;
import java.nio.file.*;
import java.sql.DriverManager;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.Consumer;
import simpaths.data.Parameters;
import simpaths.experiment.SimPathsPreparedDonors.Reuse;
import simpaths.data.XLSXfileWriter;
import simpaths.data.startingpop.DataParser;
import simpaths.model.enums.Country;
import simpaths.model.taxes.database.TaxDonorDataParser;

public final class SimPathsUserDataPreparation {
    private SimPathsUserDataPreparation() {}
    private static final String REVIEWED_POLICIES = "reviewed-policies.tsv";

    // The schedule is keyed by start year. Row order and descriptions do not select donor records.
    static List<String> policyKeys(List<List<String>> rows) {
        return rows.stream().map(row -> Integer.parseInt(row.get(1)) + "\t" + Integer.parseInt(row.get(2))
                + "\t" + row.getFirst()).sorted().toList();
    }

    // Only in the isolated preparation JVM. Never load a draft into the active simulation.
    static void verifyPolicySchedule(Path workbook, List<String> expected) throws IOException {
        var previous = Parameters.UKMODpolicyScheduleSystemYearMap;
        Parameters.UKMODpolicyScheduleSystemYearMap = new TreeMap<>();
        try {
            var names = Parameters.readUKMODpolicySchedule(Country.UK, workbook.toString());
            var policies = Parameters.UKMODpolicyScheduleSystemYearMap;
            var actual = new ArrayList<String>();
            var systems = new HashSet<Integer>();
            for (var entry : policies.entrySet()) {
                var start = entry.getKey();
                var policy = entry.getValue();
                if (!systems.add(policy.getValue()))
                    throw new IOException("UKMOD policy schedule repeats a system year");
                if (!policy.getKey().equals(names.get(start)))
                    throw new IOException("UKMOD policy readers disagree about the selected file");
                actual.add(start + "\t" + policy.getValue() + "\t" + policy.getKey() + ".txt");
            }
            Collections.sort(actual);
            if (names.size() != policies.size() || !actual.equals(expected))
                throw new IOException("UKMOD policy files or years differ from the reviewed schedule");
        } finally {
            Parameters.UKMODpolicyScheduleSystemYearMap = previous;
        }
    }

    /** Operator-only worker heap; never populated from an uploaded file or web request. */
    static String preparationHeapOption(String configured) {
        if (configured == null) return "-Xmx4096m";
        if (!configured.matches("[1-9][0-9]{2,3}"))
            throw new IllegalArgumentException("SIMPATHS_PREPARATION_HEAP_MIB must be an integer from 512 to 4096");
        int heapMiB = Integer.parseInt(configured);
        if (heapMiB < 512 || heapMiB > 4096)
            throw new IllegalArgumentException("SIMPATHS_PREPARATION_HEAP_MIB must be an integer from 512 to 4096");
        return "-Xmx" + heapMiB + "m";
    }
    static void run(Path input, Path workspace, Map<String,Path> sources, List<List<String>> schedule,
            int year, Consumer<String> progress) throws Exception {
        run(input, workspace, sources, schedule, year, progress, null);
    }
    static SimPathsPreparedDefaults run(Path input, Path workspace, Map<String,Path> sources,
            List<List<String>> schedule, int year, Consumer<String> progress, SimPathsPreparedDefaults defaults,
            SimPathsPreparedDonors... prepared) throws Exception {
        try { return runAttempt(input, workspace, sources, schedule, year, progress, defaults, prepared); }
        catch (Exception failure) { throw SimPathsPreparationStorage.forDisplay(failure); }
    }
    private static SimPathsPreparedDefaults runAttempt(Path input, Path workspace, Map<String,Path> sources, List<List<String>> schedule,
            int year, Consumer<String> progress, SimPathsPreparedDefaults defaults,
            SimPathsPreparedDonors... prepared) throws Exception {
        String heapOption = preparationHeapOption(System.getenv("SIMPATHS_PREPARATION_HEAP_MIB"));
        Files.createDirectories(workspace);
        long sourceBytes = 0;
        for (var file : sources.values()) sourceBytes += Files.size(file);
        long copyBudget = Files.getFileStore(workspace).getUsableSpace() - sourceBytes - (2L<<30);
        if (copyBudget < 0)
            throw new StartupErrors.FileProblem("Preparation needs space for candidate inputs plus at least 2 GiB working reserve");
        var storage = microsim.web.server.SessionStorage.fromEnvironment().status();
        if (Boolean.TRUE.equals(storage.get("enabled"))) {
            long remaining = ((Number)storage.get("remainingBytes")).longValue();
            copyBudget = Math.min(copyBudget, remaining - sourceBytes - (2L<<30));
            if (copyBudget < 0)
                throw new StartupErrors.FileProblem("Insufficient session allowance for candidate inputs and preparation reserve");
        }
        Path attempt = Files.createTempDirectory(workspace, "prepare-");
        boolean cleanup = true;
        Process process = null;
        Thread shutdown = null;
        Exception failure = null;
        try {
            Path candidate = attempt.resolve("input"); Files.createDirectories(candidate);
            for (var entry : sources.entrySet()) {
                Path target = candidate.resolve(entry.getKey()); Files.createDirectories(target.getParent());
                Files.copy(entry.getValue(), target);
            }
            SimPathsPolicyOrder.check(schedule, candidate::resolve);
            SimPathsUserDataStartup.writeSchedule(candidate.resolve("UKMOD/UKMODpolicySchedule.xlsx"), schedule);
            if (defaults != null) {
                progress.accept("Checking prepared UK defaults against the selected inputs...");
                if (!defaults.matchesSchedule(schedule) || !defaults.stage(candidate, sources.keySet())) {
                    progress.accept("Checking the starting population and UKMOD data separately.");
                    defaults = null;
                }
            }
            SimPathsPreparedDonors reusedDonors = null;
            if (defaults == null) {
                Reuse reuse = Reuse.NONE;
                for (var source : prepared) {
                    if (source == null) continue;
                    reuse = source.stage(candidate, year, schedule, copyBudget);
                    if (reuse == Reuse.DONORS || reuse == Reuse.BOTH) reusedDonors = source;
                    if (reuse != Reuse.NONE) break;
                }
                if (reuse == Reuse.NONE) {
                    for (var source : prepared) {
                        if (source != null && source.population().stage(candidate, year, copyBudget)) {
                            reuse = Reuse.SURVEY;
                            break;
                        }
                    }
                }
                String cp = Arrays.stream(System.getProperty("java.class.path").split(java.util.regex.Pattern.quote(File.pathSeparator)))
                        .map(p -> Path.of(p).toAbsolutePath().toString()).collect(java.util.stream.Collectors.joining(File.pathSeparator));
                Files.createDirectories(attempt.resolve("tmp"));
                progress.accept("Starting isolated input preparation; the current input database is unchanged.");
                var worker = new ProcessBuilder(Path.of(System.getProperty("java.home"), "bin", "java").toString(),
                        heapOption, "-XX:+ExitOnOutOfMemoryError", "-Djava.awt.headless=true", "-Djava.io.tmpdir="+attempt.resolve("tmp"), "-cp", cp,
                        SimPathsUserDataPreparation.class.getName(), Integer.toString(year))
                        .directory(attempt.toFile()).redirectErrorStream(true);
                switch (reuse) {
                    case NONE -> { }
                    case BOTH -> worker.command().add("reuse-both");
                    case SURVEY -> worker.command().add("donors-only");
                    case DONORS -> worker.command().addAll(List.of("population-only",
                            Integer.toString(reusedDonors.population().year())));
                    case RECALCULATE -> worker.command().add("recalculate-donors");
                }
                worker.environment().clear();
                worker.environment().put("LANG", "C.UTF-8");
                worker.environment().put("TMPDIR", attempt.resolve("tmp").toString());
                // Keep the reviewed keys outside input so the evidence is never installed.
                Files.write(attempt.resolve(REVIEWED_POLICIES), policyKeys(schedule));
                process = worker.start();
                Process child = process;
                shutdown = new Thread(child::destroyForcibly, "stop-input-preparation");
                Runtime.getRuntime().addShutdownHook(shutdown);
                // Read continuously so the worker cannot block on a full output pipe. Only known progress is published.
                var reader = Thread.ofPlatform().daemon().start(() -> {
                    try (var lines = child.inputReader()) {
                        for (String line; (line=SimPathsWebInputBudget.boundedLine(lines))!=null;) {
                            if (line.startsWith("WEB_PREP:")) progress.accept(line.substring(9));
                        }
                    } catch (IOException ignored) { }
                });
                if (!child.waitFor(60, TimeUnit.MINUTES)) {
                    child.destroyForcibly(); throw new StartupErrors.FileProblem("Preparation exceeded one hour; reduce the input size or check the dataset");
                }
                reader.join(5000);
                SimPathsPreparationStorage.requireWorkerSuccess(child.exitValue());
                SimPathsSetupService.verifyDatabase(candidate.resolve("input"), Country.UK, year);
                // The worker has exited: provision on the closed candidate, before installation
                // and before the startup controller records approved file versions.
                microsim.web.server.DatabaseQueryAccess.provision(candidate.resolve("input"));
                progress.accept("Compacting prepared inputs and checking all database contents...");
                SimPathsInputCompaction.compact(candidate.resolve("input"));
            }
            // Install only files from this attempt, with rollback on filesystem errors.
            try { install(candidate, input, attempt.resolve("backup")); }
            catch (IOException e) {
                if (e.getSuppressed().length > 0) {
                    cleanup = false;
                    progress.accept("Input installation rollback failed; preparation files retained for operator recovery. Do not Build.");
                    if (SimPathsPreparationStorage.exhausted(e))
                        throw new SimPathsPreparationStorage.Exhausted(e, true);
                    throw new StartupErrors.FileProblem("Input installation could not be rolled back. "
                            + "Do not Build. Contact the server operator.", e);
                }
                throw e;
            }
            progress.accept(defaults == null ? "Prepared inputs validated and installed. Configure parameters and Build."
                    : "Verified UK defaults installed. Configure parameters and Build.");
            return reusedDonors == null ? defaults : reusedDonors.lookup();
        } catch (Exception e) {
            failure = e;
            throw e;
        } finally {
            if (process != null && process.isAlive()) { process.destroyForcibly(); process.waitFor(10, TimeUnit.SECONDS); }
            if (shutdown != null) Runtime.getRuntime().removeShutdownHook(shutdown);
            if (cleanup) {
                try { deleteTree(attempt); }
                catch (IOException e) {
                    if (failure != null) failure.addSuppressed(e);
                    else throw e;
                }
            }
        }
    }
    static void install(Path candidate, Path input, Path backup) throws IOException {
        Files.createDirectories(input); Files.createDirectories(backup);
        List<Path> relative;
        try (var paths = Files.walk(candidate)) {
            relative = paths.filter(Files::isRegularFile).map(candidate::relativize)
                    .filter(p -> !p.toString().endsWith(".trace.db") && !p.toString().endsWith(".lock.db")).sorted().toList();
        }
        var installed = new ArrayList<Path>(); var saved = new ArrayList<Path>();
        try {
            for (Path path : relative) {
                Path target = input.resolve(path), old = backup.resolve(path);
                Files.createDirectories(target.getParent());
                if (Files.exists(target)) {
                    if (!Files.isRegularFile(target) || Files.isSymbolicLink(target)) throw new IOException("Cannot replace input " + path);
                    Files.createDirectories(old.getParent()); Files.move(target,old); saved.add(path);
                }
                Files.move(candidate.resolve(path),target); installed.add(path);
            }
        } catch (IOException e) {
            for (Path path : installed.reversed()) {
                try { Files.deleteIfExists(input.resolve(path)); } catch (IOException failure) { e.addSuppressed(failure); }
            }
            for (Path path : saved.reversed()) {
                try { Files.move(backup.resolve(path), input.resolve(path), StandardCopyOption.REPLACE_EXISTING); }
                catch (IOException failure) { e.addSuppressed(failure); }
            }
            throw e;
        }
    }
    static void deleteTree(Path root) throws IOException {
        if (!Files.exists(root)) return;
        try (var paths = Files.walk(root)) {
            for (Path p : paths.sorted(Comparator.reverseOrder()).toList()) Files.delete(p);
        }
    }
    public static void main(String[] args) {
        PrintStream progress = System.out;
        // Importers can print data in diagnostics. Never forward their raw output to the session log.
        var quietOut = new SimPathsPreparationStorage.QuietDiagnostics();
        var quietErr = new SimPathsPreparationStorage.QuietDiagnostics();
        System.setOut(quietOut);
        System.setErr(quietErr);
        String stage = "checking files";
        try {
            int year = Integer.parseInt(args[0]);
            Reuse reuse;
            if (args.length == 1) reuse = Reuse.NONE;
            else if (args.length == 2 && "reuse-both".equals(args[1])) reuse = Reuse.BOTH;
            else if (args.length == 2 && "donors-only".equals(args[1])) reuse = Reuse.SURVEY;
            else if (args.length == 3 && "population-only".equals(args[1])) reuse = Reuse.DONORS;
            else if (args.length == 2 && "recalculate-donors".equals(args[1])) reuse = Reuse.RECALCULATE;
            else throw new IllegalArgumentException("Invalid preparation mode");
            SimPathsWebInputBudget.validateDirectory(Path.of("input"));
            Parameters.setTrainingFlag(false); Parameters.validateStartYear(year);
            Parameters.startYear = year; Parameters.endYear = SimPathsStartupConfig.userData(year).endYear();
            Parameters.setWorkingDirectory(Path.of(".").toAbsolutePath().normalize().toString());
            SimPathsSetupService.registerConverters();
            Parameters.setTaxDonorInputFileName("tax_donor_population_UK");
            Parameters.setPopulationInitialisationInputFileName("population_initial_UK");
            stage = "checking the reviewed UKMOD filenames and years";
            verifyPolicySchedule(Path.of("input/UKMOD/UKMODpolicySchedule.xlsx"), Files.readAllLines(Path.of(REVIEWED_POLICIES)));
            stage = "checking the inflation worksheet in economic_time_series.xlsx";
            progress.println("WEB_PREP:Checking the inflation worksheet in economic_time_series.xlsx");
            SimPathsDonorInflation.read(Path.of("input", SimPathsUserDataStartup.ECONOMIC), List.of());
            quietOut.checkStorage(); quietErr.checkStorage();
            if (reuse == Reuse.SURVEY || reuse == Reuse.RECALCULATE || reuse == Reuse.BOTH) {
                if (!Files.isRegularFile(Path.of("input/input.mv.db"), LinkOption.NOFOLLOW_LINKS))
                    throw new IOException("Missing verified starting population");
                progress.println("WEB_PREP:Reusing verified starting population tables.");
            } else {
                stage = "importing the starting population"; progress.println("WEB_PREP:Importing the starting population");
                try (var connection = DriverManager.getConnection("jdbc:h2:file:"+Path.of("input/input").toAbsolutePath(),"sa", "")) {
                    // The legacy parser logs SQL exceptions. Detect those in this worker without changing desktop code.
                    quietErr.clearOutputSeen();
                    if (reuse == Reuse.DONORS) {
                        int previousYear = Integer.parseInt(args[2]);
                        Parameters.validateStartYear(previousYear);
                        DataParser.replaceUnprocessedUkSurvey(connection, previousYear, year);
                    } else {
                        DataParser.createDatabaseForPopulationInitialisationByYearFromCSV(Country.UK,
                                "population_initial_UK", new ArrayList<>(List.of(year)), connection);
                    }
                    quietOut.checkStorage(); quietErr.checkStorage();
                    if (quietErr.outputSeen()) throw new IOException("Population import reported an error");
                }
            }
            if (reuse == Reuse.DONORS || reuse == Reuse.BOTH) {
                progress.println("WEB_PREP:Reusing verified UKMOD donor tables and CSV.");
            } else {
                stage = "preparing tax/benefit donor data";
                if (reuse == Reuse.RECALCULATE) {
                    progress.println("WEB_PREP:Recalculating UKMOD tax units and matching keys from verified donor records.");
                    // The skipped CSV generator normally initialises the system-year map.
                    Parameters.calculateUKMODpolicySchedule(Country.UK);
                } else {
                    progress.println("WEB_PREP:Preparing tax/benefit donor data");
                    TaxDonorDataParser.constructAggregateTaxDonorPopulationCSVfile(Country.UK, false);
                    quietOut.checkStorage(); quietErr.checkStorage();
                    TaxDonorDataParser.databaseFromCSV(Country.UK, year, false);
                    quietOut.checkStorage(); quietErr.checkStorage();
                }
                Parameters.loadTimeSeriesFactorForTaxDonor(Country.UK);
                TaxDonorDataParser.populateDonorTaxUnitTables(Country.UK, false);
                quietOut.checkStorage(); quietErr.checkStorage();
            }
            stage = "validating prepared tables"; progress.println("WEB_PREP:Validating prepared tables");
            SimPathsSetupService.verifyDatabase(Path.of("input/input"), Country.UK, year);
            XLSXfileWriter.createXLSX(Parameters.getInputDirectory(), Parameters.DatabaseCountryYearFilename,
                    "Data", new String[]{"Country","Year"}, new Object[][]{{"UK",year}});
            quietOut.checkStorage(); quietErr.checkStorage();
            progress.println("WEB_PREP:Preparation complete");
            System.exit(0); // Also closes worker-only persistence resources.
        } catch (Exception e) {
            int exitCode = SimPathsPreparationStorage.workerExitCode(e, quietOut, quietErr);
            progress.println("WEB_PREP:" + (exitCode == SimPathsPreparationStorage.EXHAUSTED_EXIT
                    ? SimPathsPreparationStorage.MESSAGE
                    : "Preparation failed while " + stage + ". Check the selected input files."));
            System.exit(exitCode);
        }
    }
}
