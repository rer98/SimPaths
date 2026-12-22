/* (C) Copyright 2026, by Ross Richardson
 * Check the data dependencies of the prepared UKMOD lookup using isolated H2 databases.
 * @author ross richardson
 */
package simpaths.model.taxes;

import java.io.IOException;
import java.nio.file.*;
import java.sql.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

class DonorLookupTest {
    @TempDir Path directory;

    private static void execute(Path base, String... statements) throws SQLException {
        try (var db = DriverManager.getConnection("jdbc:h2:file:" + base, "sa", "");
             var sql = db.createStatement()) {
            for (var statement : statements) sql.execute(statement);
        }
    }

    private Path database(String name, boolean reverse) throws SQLException {
        var base = directory.resolve(name);
        execute(base, "CREATE TABLE DONORTAXUNIT(ID BIGINT PRIMARY KEY, WEIGHT DOUBLE)",
                "CREATE TABLE DONORTAXUNITPOLICY(ID BIGINT PRIMARY KEY, TUID BIGINT, "
                        + "SYSTEM_YEAR INT, ILS_ORIGY FLOAT(53), DONOR_KEY0 INT, RECEIVES_UC INT)",
                "INSERT INTO DONORTAXUNIT VALUES " + (reverse ? "(2,2),(1,1)" : "(1,1),(2,2)"),
                "INSERT INTO DONORTAXUNITPOLICY VALUES (1,1,2015,99.5,321,0),(2,2,2015,99.5,654,NULL)");
        return base;
    }

    @Test void sameDonorsSurvivePopulationReplacementAndCompaction() throws Exception {
        var first = database("first", false);
        var other = database("other", true);
        execute(first, "CREATE TABLE PERSON_UK_2019(ID BIGINT PRIMARY KEY)");
        execute(other, "CREATE TABLE PERSON_UK_2024(ID BIGINT PRIMARY KEY)",
                "INSERT INTO PERSON_UK_2024 VALUES (42)", "SHUTDOWN COMPACT");
        assertEquals(DonorLookup.donorHash(first), DonorLookup.donorHash(other));
    }

    @Test void changesInEitherLookupTableInvalidateReuse() throws Exception {
        var base = database("input", false);
        var before = DonorLookup.donorHash(base);
        for (var update : new String[]{
                "UPDATE DONORTAXUNIT SET WEIGHT=1.001 WHERE ID=1",
                "UPDATE DONORTAXUNITPOLICY SET DONOR_KEY0=322 WHERE ID=1",
                "UPDATE DONORTAXUNITPOLICY SET ILS_ORIGY=99.500001 WHERE ID=2",
                "UPDATE DONORTAXUNITPOLICY SET RECEIVES_UC=0 WHERE ID=2",
                "DELETE FROM DONORTAXUNITPOLICY WHERE ID=1"}) {
            execute(base, update);
            var after = DonorLookup.donorHash(base);
            assertNotEquals(before, after, update);
            before = after;
        }
    }

    @Test void missingInputsCannotMatchOrCreateADatabase() throws Exception {
        var missing = directory.resolve("absent");
        assertThrows(IOException.class, () -> DonorLookup.donorHash(missing));
        assertFalse(Files.exists(directory.resolve("absent.mv.db")));
        var base = database("input", false);
        execute(base, "DROP TABLE DONORTAXUNITPOLICY");
        assertThrows(IOException.class, () -> DonorLookup.donorHash(base));
    }
}
