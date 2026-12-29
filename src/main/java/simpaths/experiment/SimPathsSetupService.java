package simpaths.experiment;

import java.io.IOException;
import java.nio.file.*;
import java.util.List;
import org.apache.commons.beanutils.ConvertUtils;
import org.apache.commons.beanutils.Converter;
import simpaths.data.Parameters;
import simpaths.data.XLSXfileWriter;
import simpaths.model.enums.Country;
import simpaths.model.enums.UnionMatchingMethod;

/* (C) Copyright 2026, by Ross Richardson
 *
 * Non-visual preparation shared by desktop CLI and the web bootstrap.
 *
 * @author ross richardson
 *
 */
public final class SimPathsSetupService {
    private SimPathsSetupService() {}
    /** Only use in a private workspace. Rebuilding an existing database is explicit. */
    public static void prepareQuickStart(SimPathsStartupConfig config, boolean rebuild) throws IOException {
        Parameters.setTrainingFlag(true);
        Parameters.validateStartYear(config.startYear());
        registerConverters();
        Path input = Path.of(Parameters.getInputDirectory());
        // Only a definitely absent database permits automatic preparation.
        if (!rebuild && !Files.notExists(input.resolve("input.mv.db"))) {
            verifyDatabase(input.resolve("input"));
            Parameters.setTaxDonorInputFileName("tax_donor_population_" + config.country());
            System.out.println("Reusing existing UK/2021 input database after basic readiness checks");
            return;
        }
        Path population = input.resolve("InitialPopulations/training/training_population_initial_UK_2021.csv");
        Path schedule = input.resolve("UKMOD/UKMODoutput/training/UKMODpolicySchedule.xlsx");
        if (!Files.isRegularFile(population) || !Files.isRegularFile(schedule)) {
            throw new IOException("UK/2021 training population and policy template are required for preparation");
        }
        Files.copy(schedule, input.resolve("UKMOD/UKMODpolicySchedule.xlsx"), StandardCopyOption.REPLACE_EXISTING);
        // Quick Start uses the supplied schedule, including any non-default policy years.
        XLSXfileWriter.createXLSX(input.toString(), Parameters.DatabaseCountryYearFilename, "Data",
                new String[]{"Country", "Year"}, new Object[][]{{config.country().toString(), config.startYear()}});
        Parameters.databaseSetup(config.country(), false, config.startYear());
        verifyDatabase(input.resolve("input"));
        System.out.println("Prepared UK/2021 training inputs");
    }

    /** Read-only Build check; never regenerates inputs or scans/hashes the input tree. */
    public static void requirePreparedInputs() {
        try {
            verifyDatabase(Path.of(Parameters.getInputDirectory(), "input"));
        } catch (IOException e) {
            throw new IllegalArgumentException("Input database readiness check failed: " + e.getMessage()
                    + ". Resolve access problems or explicitly prepare the private workspace "
                    + "with --rebuild-inputs if regeneration is intended. No automatic rebuild was attempted.", e);
        }
    }

    static void verifyDatabase(Path databaseBase) throws IOException {
        verifyDatabase(databaseBase, Country.UK, 2021);
    }

    static void verifyDatabase(Path databaseBase, Country country, int year) throws IOException {
        // The legacy CSV importers can log SQL failures and return; existence is
        // insufficient evidence that their output is ready for model building.
        try (var connection = java.sql.DriverManager.getConnection(
                "jdbc:h2:file:" + databaseBase.toAbsolutePath() + ";IFEXISTS=TRUE;ACCESS_MODE_DATA=r", "sa", "");
             var statement = connection.createStatement()) {
            for (String table : List.of("HOUSEHOLD_" + country + "_" + year, "BENEFITUNIT_" + country + "_" + year, "PERSON_" + country + "_" + year,
                    "DONORPERSON", "DONORTAXUNIT", "DONORPERSONPOLICY", "DONORTAXUNITPOLICY")) {
                try (var rows = statement.executeQuery("SELECT 1 FROM " + table + " LIMIT 1")) {
                    if (!rows.next()) throw new IOException("Prepared table is empty: " + table);
                }
            }
        } catch (java.sql.SQLException e) {
            throw new IOException("Prepared database is incomplete or unavailable: " + e.getMessage(), e);
        }
    }

    public static void registerConverters() {
        ConvertUtils.register(new Converter() {
            @Override
            public <T> T convert(Class<T> type, Object value) {
                if (value == null || value.toString().isBlank()) {
                    return type.cast(UnionMatchingMethod.ParametricNoRegion);
                }
                try {
                    return type.cast(UnionMatchingMethod.valueOf(value.toString()));
                } catch (IllegalArgumentException e) {
                    return type.cast(UnionMatchingMethod.ParametricNoRegion);
                }
            }
        }, UnionMatchingMethod.class);
    }
}
