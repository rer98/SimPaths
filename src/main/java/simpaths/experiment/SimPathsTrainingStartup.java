/* (C) Copyright 2026, by Ross Richardson
 * Configurable UK training startup using desktop import routines and explicit confirmation.
 * @author ross richardson
 */
package simpaths.experiment;

import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.function.Consumer;
import microsim.web.SimulationServer;
import microsim.web.server.WebStartupProvider;
import org.apache.poi.ss.usermodel.*;
import simpaths.data.Parameters;
import simpaths.data.startingpop.DataParser;
import simpaths.model.enums.Country;
import simpaths.model.taxes.database.TaxDonorDataParser;

public final class SimPathsTrainingStartup implements WebStartupProvider {
    private final Path input;
    private String approvedTraining, approvedTop;

    public SimPathsTrainingStartup() { this(Path.of(Parameters.getInputDirectory())); }
    SimPathsTrainingStartup(Path input) { this.input = input; }

    @Override public Map<String, Object> describe() {
        return Map.of("title", "Configure SimPaths UK training session",
                "description", "This session uses supplied UK training data for 2021 and a read-only policy schedule. "
                        + "Choose any preparation steps below before the first Build.",
                "choices", List.of(
                        Map.of("id", "population", "label", "Rebuild starting-population database from supplied training files"),
                        Map.of("id", "tax", "label", "Rebuild tax/benefit database from supplied training files")));
    }

    private Path trainingSchedule() { return input.resolve("UKMOD/UKMODoutput/training/UKMODpolicySchedule.xlsx"); }
    private Path topSchedule() { return input.resolve("UKMOD/UKMODpolicySchedule.xlsx"); }

    private static String digest(Path path) throws Exception {
        if (!Files.exists(path)) return "absent";
        try (var stream = Files.newInputStream(path)) {
            var md = MessageDigest.getInstance("SHA-256");
            byte[] buffer = new byte[65536];
            for (int count; (count = stream.read(buffer)) != -1;) md.update(buffer, 0, count);
            return HexFormat.of().formatHex(md.digest());
        }
    }

    private List<List<String>> scheduleRows() throws Exception {
        try (var stream = Files.newInputStream(trainingSchedule()); var workbook = WorkbookFactory.create(stream)) {
            Sheet sheet = workbook.getSheet("UK");
            if (sheet == null) throw new IllegalArgumentException("Training policy schedule has no UK sheet");
            var rows = new ArrayList<List<String>>();
            var formatter = new DataFormatter(Locale.UK);
            for (Row row : sheet) {
                var values = new ArrayList<String>();
                for (int col = 0; col < row.getLastCellNum(); col++) values.add(formatter.formatCellValue(row.getCell(col)));
                rows.add(values);
            }
            return rows;
        }
    }

    @Override public Map<String, Object> review(Map<String, Boolean> choices) throws Exception {
        if (!Set.of("population", "tax").containsAll(choices.keySet()))
            throw new IllegalArgumentException("Unknown preparation choice");
        if (!Files.isRegularFile(trainingSchedule())) throw new IllegalArgumentException("Missing training policy schedule");
        var warnings = new ArrayList<String>();
        warnings.add("Each Build copies the supplied training schedule to input/UKMOD/UKMODpolicySchedule.xlsx, replacing that file. "
                + "Both schedule files are read-only in this deployment. Clicking Continue confirms this replacement for the session.");
        if (choices.getOrDefault("population", false)) warnings.add(
                "Recreate the starting-population tables in input/input.mv.db from the supplied training CSV files. "
                        + "This also resets the index of saved processed populations.");
        if (choices.getOrDefault("tax", false)) warnings.add(
                "Recreate input/tax_donor_population_UK.csv and the tax/benefit tables in input/input.mv.db "
                + "from the supplied training files. This preparation also copies the supplied training schedule "
                + "to input/UKMOD/UKMODpolicySchedule.xlsx.");
        // Review tokens detect changed files without hashing the large input database.
        var stamps = new TreeMap<String, String>();
        List<Path> paths = new ArrayList<>(List.of(input.resolve("input.mv.db"), input.resolve("tax_donor_population_UK.csv")));
        for (String directory : List.of("InitialPopulations/training", "UKMOD/UKMODoutput/training")) {
            try (var files = Files.list(input.resolve(directory))) { paths.addAll(files.filter(Files::isRegularFile).toList()); }
        }
        for (Path path : paths) stamps.put(input.relativize(path).toString(), Files.exists(path)
                ? Files.size(path) + ":" + Files.getLastModifiedTime(path) : "absent");
        return Map.of("warnings", warnings, "schedule", scheduleRows(), "trainingDigest", digest(trainingSchedule()),
                "topDigest", digest(topSchedule()), "fileVersions", stamps);
    }

    @Override public void prepare(Map<String, Boolean> choices, Consumer<String> progress) throws Exception {
        // Do not call databaseSetup: it deletes the whole database, unlike the Swing choices.
        approvedTraining = null;
        SimPathsSetupService.registerConverters();
        Parameters.setTrainingFlag(true);
        Parameters.setTaxDonorInputFileName("tax_donor_population_UK");
        Parameters.loadTimeSeriesFactorMaps(Country.UK);
        Parameters.instantiateAlignmentMaps();
        if (choices.getOrDefault("population", false)) {
            progress.accept("Importing starting population from supplied training files...");
            DataParser.databaseFromCSV(Country.UK, false);
        }
        if (choices.getOrDefault("tax", false)) {
            progress.accept("Preparing tax/benefit donor data from supplied training files...");
            TaxDonorDataParser.constructAggregateTaxDonorPopulationCSVfile(Country.UK, false);
            TaxDonorDataParser.databaseFromCSV(Country.UK, 2021, false);
            Parameters.loadTimeSeriesFactorForTaxDonor(Country.UK);
            TaxDonorDataParser.populateDonorTaxUnitTables(Country.UK, false);
        }
        progress.accept("Checking prepared database readiness...");
        SimPathsSetupService.verifyDatabase(input.resolve("input"));
        // Trusted startup setup, before recording approved versions. Queries never create accounts.
        microsim.web.server.DatabaseQueryAccess.provision(input.resolve("input"));
        // Importers close their JDBC connections and donor EntityManagerFactory.
        // No model has been built yet. Reusing packaged inputs does no compaction.
        if (choices.getOrDefault("population", false) || choices.getOrDefault("tax", false)) {
            progress.accept("Compacting prepared inputs and checking all database contents...");
            SimPathsInputCompaction.compact(input.resolve("input"));
        }
        approvedTraining = digest(trainingSchedule());
        approvedTop = digest(topSchedule());
    }

    @Override public void validateBuild() throws Exception {
        if (approvedTraining == null) throw new IllegalArgumentException("Complete startup confirmation before Build.");
        String top = digest(topSchedule());
        if (!approvedTraining.equals(digest(trainingSchedule()))
                || !(top.equals(approvedTop) || top.equals(approvedTraining)))
            throw new IllegalArgumentException("Policy schedule changed since confirmation. Review startup again before the first Build; "
                    + "after Build has started, launch a new session to reconfigure inputs.");
    }

    public static void main(String[] args) {
        if (args.length != 0) throw new IllegalArgumentException("This launcher takes no arguments");
        Parameters.setTrainingFlag(true);
        SimPathsStart.configureWeb(SimPathsStartupConfig.quickStart());
        SimPathsSetupService.registerConverters();
        SimulationServer.setStartupProvider(new SimPathsTrainingStartup());
        SimPathsVisualiser.startServer();
    }
}
