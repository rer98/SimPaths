/* (C) Copyright 2026, by Ross Richardson
 *
 * Sim Paths Model Test.
 *
 * @author ross richardson
 *
 */

package simpaths.model;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import microsim.data.db.DatabaseUtils;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import simpaths.model.enums.Country;

class SimPathsModelTest {

    @Test
    void repetitionsAppendSettingsBesideTheSharedInputDatabase(@TempDir Path output) throws Exception {
        Path input = Files.createDirectories(output.resolve("first/input"));
        String previous = DatabaseUtils.databaseInputUrl;
        try {
            DatabaseUtils.databaseInputUrl = input.resolve("input").toString();
            var save = SimPathsModel.class.getDeclaredMethod("saveRunParameters");
            save.setAccessible(true);
            for (long seed : new long[] {606L, 607L, 608L}) {
                var model = new SimPathsModel(Country.UK, 2021);
                model.setRandomSeedIfFixed(seed);
                save.invoke(model);
            }
            var seeds = Files.readAllLines(input.resolve("options.txt")).stream()
                    .filter(line -> line.startsWith("randomSeedIfFixed: ")).toList();
            assertEquals(List.of("randomSeedIfFixed: 606", "randomSeedIfFixed: 607",
                    "randomSeedIfFixed: 608"), seeds);
        } finally {
            DatabaseUtils.databaseInputUrl = previous;
        }
    }
}
