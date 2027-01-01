package simpaths.experiment;

import java.io.IOException;
import java.nio.file.Path;
import java.util.List;
import org.apache.commons.beanutils.ConvertUtils;
import org.apache.commons.beanutils.Converter;
import simpaths.model.enums.Country;
import simpaths.model.enums.UnionMatchingMethod;

/* (C) Copyright 2026, by Ross Richardson
 *
 * Shared desktop and web converters and read-only input database checks.
 *
 * @author ross richardson
 *
 */
public final class SimPathsSetupService {
    private SimPathsSetupService() {}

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
