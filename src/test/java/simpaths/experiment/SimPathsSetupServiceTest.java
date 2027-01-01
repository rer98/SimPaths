/* (C) Copyright 2026, by Ross Richardson
 *
 * Sim Paths Setup Service Test.
 *
 * @author ross richardson
 *
 */

package simpaths.experiment;

import java.nio.file.*;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.apache.commons.beanutils.ConvertUtils;
import simpaths.model.enums.UnionMatchingMethod;
import static org.junit.jupiter.api.Assertions.*;
import simpaths.model.enums.Country;

class SimPathsSetupServiceTest {
    @TempDir Path temporary;

    @Test void profileRejectsConflictingAndInvalidBuildValues() {
        var config = new SimPathsStartupConfig(Country.UK, 2021, 2026, 50000, 606L, true, null);
        assertEquals(50000, config.populationSize());
        assertEquals(2026, config.endYear());
        assertEquals(606L, config.seed());
        assertTrue(config.includeObserver());
        config.validateBuildParameters(Map.of("startYear", 2021.0, "endYear", "2026", "popSize", 50000));
        for (Map<String, Object> bad : java.util.List.<Map<String, Object>>of(
                Map.of("startYear", 2011), Map.of("startYear", 2021.5),
                Map.of("popSize", 0), Map.of("endYear", 2018))) {
            assertThrows(IllegalArgumentException.class, () -> config.validateBuildParameters(bad));
        }
    }

    @Test void sharedConverterPreservesDesktopFallback() {
        SimPathsSetupService.registerConverters();
        assertEquals(UnionMatchingMethod.ParametricNoRegion,
                ConvertUtils.convert("", UnionMatchingMethod.class));
        assertEquals(UnionMatchingMethod.ParametricNoRegion,
                ConvertUtils.convert("unrecognised", UnionMatchingMethod.class));
    }

    @Test void databaseVerificationRequiresAllPopulatedTablesWithoutCreatingMissingDatabase() throws Exception {
        Path base = temporary.resolve("input");
        assertThrows(java.io.IOException.class, () -> SimPathsSetupService.verifyDatabase(base, Country.UK, 2021));
        assertFalse(Files.exists(temporary.resolve("input.mv.db")));
        try (var connection = java.sql.DriverManager.getConnection("jdbc:h2:file:" + base, "sa", "");
             var statement = connection.createStatement()) {
            statement.execute("CREATE TABLE HOUSEHOLD_UK_2021(ID INT)");
        }
        assertThrows(java.io.IOException.class, () -> SimPathsSetupService.verifyDatabase(base, Country.UK, 2021));
        try (var connection = java.sql.DriverManager.getConnection("jdbc:h2:file:" + base, "sa", "");
             var statement = connection.createStatement()) {
            for (String table : java.util.List.of("HOUSEHOLD_UK_2021", "BENEFITUNIT_UK_2021", "PERSON_UK_2021",
                    "DONORPERSON", "DONORTAXUNIT", "DONORPERSONPOLICY", "DONORTAXUNITPOLICY")) {
                statement.execute("CREATE TABLE IF NOT EXISTS " + table + "(ID INT)");
                statement.execute("INSERT INTO " + table + " VALUES(1)");
            }
        }
        byte[] before = Files.readAllBytes(temporary.resolve("input.mv.db"));
        SimPathsSetupService.verifyDatabase(base, Country.UK, 2021);
        assertThrows(java.io.IOException.class, () -> SimPathsSetupService.verifyDatabase(base, Country.UK, 2022));
        assertArrayEquals(before, Files.readAllBytes(temporary.resolve("input.mv.db")));
    }
}
