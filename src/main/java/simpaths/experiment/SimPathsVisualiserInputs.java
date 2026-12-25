/* (C) Copyright 2026, by Ross Richardson
 * Check the native SingleRun exports and hold them against session cleanup while in use.
 * @author ross richardson
 */
package simpaths.experiment;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import microsim.data.StorageProtection;
import microsim.web.server.CompletedRun;
import simpaths.model.SimPathsModel;

/**
 * Server-side only. Open on a processing thread, never from the engine's End
 * callback or a status poll. Keep the handle open until the reader has finished.
 */
public final class SimPathsVisualiserInputs implements AutoCloseable {
    public enum Status {
        PENDING, AVAILABLE, SETTINGS_UNAVAILABLE, CSV_DISABLED, PERSON_EXPORT_DISABLED,
        BENEFIT_UNIT_EXPORT_DISABLED, NO_YEAR_AFTER_START, INITIAL_YEAR_NOT_EXPORTED, NON_ANNUAL_EXPORT,
        PERSON_FILE_UNAVAILABLE, BENEFIT_UNIT_FILE_UNAVAILABLE, INVALID_EXPORT,
        INCOMPLETE_YEARS
    }

    private Status status;
    private final StorageProtection.FileClaim claim;
    private final Path csvDirectory;

    private final int number;
    final int startYear;
    final int endYear;

    private SimPathsVisualiserInputs(Status status, Path csvDirectory, int number, int start, int end) {
        this.status = status;
        this.csvDirectory = csvDirectory;
        this.number = number;
        this.startYear = start;
        this.endYear = end;
        this.claim = csvDirectory == null ? null : StorageProtection.protectFiles(
                csvDirectory.resolve("Person.csv"), csvDirectory.resolve("BenefitUnit.csv"));
    }

    private static SimPathsVisualiserInputs unavailable(Status status) {
        return new SimPathsVisualiserInputs(status, null, 0, 0, 0);
    }

    public Status status() { return status; }

    public Path csvDirectory() {
        if (status != Status.AVAILABLE) throw new IllegalStateException(status.name());
        return csvDirectory;
    }

    @Override public void close() {
        if (claim != null) claim.close();
    }

    private static Map<String, String> settings(CompletedRun run, Class<?> component) {
        Map<String, String> values = new HashMap<>();
        for (var parameter : run.buildParameters()) {
            if (component.getName().equals(parameter.component()))
                values.put(parameter.parameter(), parameter.value());
        }
        return values;
    }

    // SimPaths can seed the random generator directly without changing the engine seed.
    public static long seed(CompletedRun run) {
        var model = settings(run, SimPathsModel.class);
        return "true".equals(model.get("fixRandomSeed"))
                ? Long.parseLong(model.get("randomSeedIfFixed")) : run.engineSeed();
    }

    /** Use a snapshot from SimulationServer.completedRuns(), never a client-supplied path. */
    public static SimPathsVisualiserInputs open(CompletedRun run) {
        var inputs = reserve(run);
        inputs.validate();
        return inputs;
    }

    // In-memory only. Reserve before Reset can retire the run for cleanup.
    static SimPathsVisualiserInputs reserve(CompletedRun run) {
        var collector = settings(run, SimPathsCollector.class);
        if ("false".equals(collector.get("exportToCSV"))) return unavailable(Status.CSV_DISABLED);
        if ("false".equals(collector.get("persistPersons"))) return unavailable(Status.PERSON_EXPORT_DISABLED);
        if ("false".equals(collector.get("persistBenefitUnits"))) return unavailable(Status.BENEFIT_UNIT_EXPORT_DISABLED);
        if (!"true".equals(collector.get("exportToCSV")) || !"true".equals(collector.get("persistPersons"))
                || !"true".equals(collector.get("persistBenefitUnits"))) return unavailable(Status.SETTINGS_UNAVAILABLE);

        var model = settings(run, SimPathsModel.class);
        int start, end;
        try {
            start = Integer.parseInt(model.get("startYear"));
            end = Integer.parseInt(model.get("endYear"));
            // The calculator drops the first exported year as the initial population.
            if (end <= start) return unavailable(Status.NO_YEAR_AFTER_START);
            if (Long.parseLong(collector.get("dataDumpStartTime")) != 0)
                return unavailable(Status.INITIAL_YEAR_NOT_EXPORTED);
            if (Double.parseDouble(collector.getOrDefault("dataDumpTimePeriod", "")) != 1.0)
                return unavailable(Status.NON_ANNUAL_EXPORT);
        } catch (NumberFormatException e) {
            return unavailable(Status.SETTINGS_UNAVAILABLE);
        }

        if (run.directory() == null) return unavailable(Status.PERSON_FILE_UNAVAILABLE);
        return new SimPathsVisualiserInputs(Status.PENDING, run.directory().resolve("csv"),
                run.runNumber(), start, end);
    }

    // Only the owning worker scans the files, outside engine and storage locks.
    void validate() {
        if (status != Status.PENDING) return;
        Path people = csvDirectory.resolve("Person.csv");
        Path units = csvDirectory.resolve("BenefitUnit.csv");
        try {
            if (!readable(people)) status = Status.PERSON_FILE_UNAVAILABLE;
            else if (!readable(units)) status = Status.BENEFIT_UNIT_FILE_UNAVAILABLE;
            else {
                status = check(people, number, startYear, endYear, List.of("id_Person", "idBu", "wgt"));
                if (status == Status.AVAILABLE)
                    status = check(units, number, startYear, endYear, List.of("id_BenefitUnit"));
            }
        } catch (IOException | NumberFormatException e) {
            status = Status.INVALID_EXPORT;
        } finally {
            if (status != Status.AVAILABLE) close();
        }
    }

    private static boolean readable(Path file) throws IOException {
        return Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS) && Files.isReadable(file)
                && file.toRealPath().equals(file);
    }

    // Both files must independently cover the same complete, ordered interval.
    private static Status check(Path file, int number, int start, int end, List<String> required) throws IOException {
        // Native ExportCSV writes unquoted, single-line records. Only decode the run
        // and year here. Allocating every model field would duplicate the calculator's work.
        try (var reader = Files.newBufferedReader(file)) {
            String first = reader.readLine();
            if (first == null || !first.startsWith("run,time,")) return Status.INVALID_EXPORT;
            var header = List.of(first.split(",", -1));
            if (!header.containsAll(required)) return Status.INVALID_EXPORT;
            String prefix = number + ",";
            long previous = (long) start - 1;
            String row;
            while ((row = reader.readLine()) != null) {
                int timeEnd = row.indexOf(',', prefix.length());
                if (!row.startsWith(prefix) || timeEnd < 0 || row.endsWith(",")
                        || row.indexOf('"') >= 0 || columns(row) != header.size())
                    return Status.INVALID_EXPORT;
                double year = Double.parseDouble(row.substring(prefix.length(), timeEnd));
                if (year < start || year > end || (year != previous && year != previous + 1))
                    return Status.INCOMPLETE_YEARS;
                previous = (long) year;
            }
            return previous == end ? Status.AVAILABLE : Status.INCOMPLETE_YEARS;
        }
    }

    private static int columns(String row) {
        int count = 1;
        for (int i = 0; i < row.length(); i++) {
            if (row.charAt(i) == ',') count++;
        }
        return count;
    }
}
