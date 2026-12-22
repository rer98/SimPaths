/* (C) Copyright 2026, by Ross Richardson
 * Reuse UK survey tables only from a verified image or this startup session.
 * @author ross richardson
 */
package simpaths.experiment;

import java.io.IOException;
import java.nio.file.*;
import java.sql.*;
import microsim.web.server.DatabaseQueryAccess;
import simpaths.model.enums.Country;
import static simpaths.experiment.SimPathsPreparedDefaults.hash;

/** A closed input database, never a saved simulation sample or a donor lookup. */
record SimPathsPreparedPopulation(int year, String surveyHash, Path database, String databaseHash) {
    static String survey(int year) {
        return "InitialPopulations/population_initial_UK_" + year + ".csv";
    }

    static SimPathsPreparedPopulation installed(Path input, int year) throws IOException {
        var database = input.resolve("input.mv.db");
        return new SimPathsPreparedPopulation(year, hash(input.resolve(survey(year))), database, hash(database));
    }

    boolean stage(Path candidate, int selectedYear, long copyBudget) throws IOException {
        if (year != selectedYear || surveyHash == null || databaseHash == null) return false;
        if (!surveyHash.equals(hash(candidate.resolve(survey(year))))) return false;
        return copyDatabase(candidate, copyBudget);
    }

    boolean copyDatabase(Path candidate, long copyBudget) throws IOException {
        if (databaseHash == null) return false;
        Path copy = candidate.resolve("input.mv.db");
        if (Files.exists(copy, LinkOption.NOFOLLOW_LINKS)) throw new IOException("Expected a fresh preparation directory");
        boolean ready = false;
        try {
            if (!Files.isRegularFile(database, LinkOption.NOFOLLOW_LINKS)
                    || Files.size(database) > copyBudget) return false;
            // Check the actual copy before opening H2. Never open an uploaded database.
            try (var in = Files.newInputStream(database, LinkOption.NOFOLLOW_LINKS)) {
                Files.copy(in, copy);
            }
            if (!databaseHash.equals(hash(copy))) return false;
            Path base = candidate.resolve("input");
            SimPathsSetupService.verifyDatabase(base, Country.UK, year);
            try (var db = DriverManager.getConnection(DatabaseQueryAccess.url(base, true), "sa", "");
                 var statement = db.createStatement();
                 var rows = statement.executeQuery("SELECT 1 FROM PROCESSED LIMIT 1")) {
                if (rows.next()) return false;
            }
            ready = true;
            return true;
        } catch (SQLException | IOException invalid) {
            if (SimPathsPreparationStorage.exhausted(invalid))
                throw new SimPathsPreparationStorage.Exhausted(invalid);
            return false;
        } finally {
            if (!ready) Files.deleteIfExists(copy);
        }
    }
}
