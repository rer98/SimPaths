/* (C) Copyright 2026, by Ross Richardson
 * Verify public UK SingleRun defaults before installing private session copies.
 * @author ross richardson
 */
package simpaths.experiment;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import microsim.annotation.GUIparameter;
import microsim.web.server.WorkbookBudget;
import simpaths.model.SimPathsModel;
import simpaths.model.enums.Country;

final class SimPathsPreparedDefaults {
    static final Path HOME = Path.of("/opt/simpaths-defaults");
    static final Path LOOKUP = Path.of("prepared-donor-lookup.bin.gz");
    static final String SAMPLE = "sample.mv.db";
    static final List<String> OUTPUTS = List.of("input.mv.db", "DatabaseCountryYear.xlsx", "tax_donor_population_UK.csv");
    static final String SWITCH = "USE_PREPARED_SIMULATION_POPULATION";
    static final int VERSION = 2;
    record Receipt(int version, int year, String jar, List<List<String>> schedule, Map<String,String> inputs,
                   Map<String,String> outputs, String lookup, String verifiedSample, Map<String,String> parameters,
                   Map<Integer,Double> inflation) {}

    private final Path home;
    private final Receipt receipt;
    private final boolean allowSample;
    private Path sessionSample;

    private SimPathsPreparedDefaults(Path home, Receipt receipt, boolean allowSample) {
        this.home = home;
        this.receipt = receipt;
        this.allowSample = allowSample;
    }

    static SimPathsPreparedDefaults forModel() {
        return forModel(HOME, Path.of("app.jar"), "true".equals(System.getenv(SWITCH)));
    }

    int year() { return receipt.year(); }

    SimPathsPreparedDefaults lookupOnly() {
        return new SimPathsPreparedDefaults(home, receipt, false);
    }

    SimPathsPreparedDonors donors() {
        return new SimPathsPreparedDonors(population(), receipt.schedule(), receipt.inputs(),
                receipt.outputs().get("tax_donor_population_UK.csv"), lookupOnly(), receipt.inflation());
    }

    static SimPathsPreparedDefaults find(Path home, Path jar, int year, List<List<String>> rows, boolean allowSample) {
        var image = forYear(home, jar, year, allowSample);
        return image != null && image.matchesSchedule(rows) ? image : null;
    }

    boolean matchesSchedule(List<List<String>> rows) {
        return rows.equals(receipt.schedule());
    }

    SimPathsPreparedPopulation population() {
        return new SimPathsPreparedPopulation(receipt.year(),
                receipt.inputs().get(SimPathsPreparedPopulation.survey(receipt.year())),
                home.resolve("input.mv.db"), receipt.outputs().get("input.mv.db"));
    }

    static SimPathsPreparedDefaults forYear(Path home, Path jar, int year, boolean allowSample) {
        var image = forModel(home, jar, allowSample);
        return image != null && year == image.year() ? image : null;
    }

    static SimPathsPreparedDefaults forModel(Path home, Path jar, boolean allowSample) {
        try {
            Path file = home.resolve("receipt.json");
            if (!Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS)) return null;
            var r = new ObjectMapper().readValue(file.toFile(), Receipt.class);
            if (r.version() != VERSION || r.year() < 1900 || r.year() > 2500 || r.schedule() == null || r.inputs() == null
                    || !hash(jar).equals(r.jar()) || !r.outputs().keySet().equals(Set.copyOf(OUTPUTS))) return null;
            return new SimPathsPreparedDefaults(home, r, allowSample);
        } catch (IOException | RuntimeException invalid) {
            return null;
        }
    }

    static String hash(Path file) throws IOException {
        if (!Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS)) throw new IOException("Missing regular input");
        return SimPathsInputCompaction.digest(file);
    }

    static Map<String,String> hashes(Path root, Collection<String> names) throws IOException {
        var result = new TreeMap<String,String>();
        for (String name : names) result.put(name, hash(root.resolve(name)));
        return result;
    }

    // The receipt also covers model-only workbooks for the separate saved sample
    // check. Their values do not determine the survey or UKMOD tables.
    private boolean matchesPreparation(Path candidate, Set<String> names) throws IOException {
        var required = Set.of(SimPathsUserDataStartup.ECONOMIC);
        if (receipt.inputs() == null || !names.equals(receipt.inputs().keySet()) || !names.containsAll(required))
            return false;
        for (String name : names) {
            Path file = candidate.resolve(name);
            if (hash(file).equals(receipt.inputs().get(name))) continue;
            if (required.contains(name)) {
                if (!SimPathsDonorInflation.matches(receipt.inflation(), file, receipt.schedule())) return false;
                continue;
            }
            if (!SimPathsUserDataStartup.parameterPath(name)) return false;
            // The ordinary worker checks workbook limits. Keep that protection
            // when installing a replacement alongside the verified database.
            WorkbookBudget.validate(file, name);
        }
        return true;
    }

    boolean stage(Path candidate, Set<String> names) throws IOException {
        if (!matchesPreparation(candidate, names)) return false;
        boolean ready = false;
        try {
            for (String name : OUTPUTS) {
                Path source = home.resolve(name);
                if (!Files.isRegularFile(source, LinkOption.NOFOLLOW_LINKS)) return false;
                // Image artifacts are read-only. Give the session its own writable files.
                try (var in = Files.newInputStream(source)) { Files.copy(in, candidate.resolve(name)); }
            }
            if (!hashes(candidate, OUTPUTS).equals(receipt.outputs())) return false;
            SimPathsSetupService.verifyDatabase(candidate.resolve("input"), Country.UK, receipt.year());
            ready = true;
            return true;
        } catch (IOException invalid) {
            if (SimPathsPreparationStorage.exhausted(invalid)) throw invalid;
            return false;
        } finally {
            if (!ready) for (String name : OUTPUTS) Files.deleteIfExists(candidate.resolve(name));
        }
    }

    boolean lookupAvailable() {
        try { return hash(LOOKUP).equals(receipt.lookup()); }
        catch (IOException missing) { return false; }
    }

    // The initial release only reuses a tested, unchanged model configuration.
    // A new GUI field automatically participates in the comparison.
    static Map<String,String> parameters(SimPathsModel model) {
        var values = new TreeMap<String,String>();
        values.put("country", model.getCountry().name());
        values.put("useWeights", Boolean.toString(model.isUseWeights()));
        values.put("maxAge", String.valueOf(model.getMaxAge()));
        values.put("ignoreTargetsAtPopulationLoad", Boolean.toString(model.isIgnoreTargetsAtPopulationLoad()));
        for (var field : SimPathsModel.class.getDeclaredFields()) {
            if (!field.isAnnotationPresent(GUIparameter.class)) continue;
            try {
                field.setAccessible(true);
                values.put(field.getName(), String.valueOf(field.get(model)));
            } catch (IllegalAccessException e) { throw new IllegalStateException(e); }
        }
        return values;
    }

    boolean matchesSample(SimPathsModel model, Path input) throws IOException {
        if (!allowSample || receipt.verifiedSample() == null || !Boolean.TRUE.equals(model.getFixRandomSeed())
                || !parameters(model).equals(receipt.parameters())) return false;
        var books = SimPathsUserDataStartup.parameterWorkbooks(input);
        var expected = new TreeMap<>(receipt.inputs());
        expected.keySet().removeIf(name -> !SimPathsUserDataStartup.parameterPath(name));
        return hashes(input, books.keySet()).equals(expected);
    }

    String sampleFor(SimPathsModel model, Path input, Path workspace) {
        try {
            if (!matchesSample(model, input)) return null;
            if (sessionSample == null) {
                Path directory = Files.createTempDirectory(workspace, "sample-");
                try {
                    Path copy = directory.resolve(SAMPLE);
                    try (var in = Files.newInputStream(home.resolve(SAMPLE))) { Files.copy(in, copy); }
                    if (!hash(copy).equals(receipt.verifiedSample())) throw new IOException("Sample changed");
                    sessionSample = directory.resolve("sample").toAbsolutePath();
                } finally {
                    if (sessionSample == null) SimPathsUserDataPreparation.deleteTree(directory);
                }
            }
            return sessionSample.toString();
        } catch (IOException | RuntimeException unavailable) {
            System.out.println("Prepared population unavailable. Sampling from the selected survey.");
            return null;
        }
    }
}
