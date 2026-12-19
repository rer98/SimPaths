/* (C) Copyright 2026, by Ross Richardson
 * Exercise SingleRun export eligibility, year coverage and temporary cleanup exclusions.
 * @author ross richardson
 */
package simpaths.experiment;

import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import microsim.data.GUIParameterHistory;
import microsim.data.StorageProtection;
import microsim.web.server.CompletedRun;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import simpaths.model.SimPathsModel;
import simpaths.model.enums.Country;
import static org.junit.jupiter.api.Assertions.*;
import static simpaths.experiment.SimPathsVisualiserInputs.Status.*;

class SimPathsVisualiserInputsTest {
    @TempDir Path directory;
    private final SimPathsModel model = new SimPathsModel(Country.UK, 2019);
    private final SimPathsCollector collector = new SimPathsCollector(model);
    private Path people, units;
    private static final String PERSON = "run,time,id_Person,idBu,wgt\n";
    private static final String UNIT = "run,time,id_BenefitUnit\n";

    @BeforeEach void exports() throws Exception {
        model.setEndYear(2021);
        model.setFixRandomSeed(true);
        model.setRandomSeedIfFixed(606L);
        Path csv = Files.createDirectory(directory.resolve("csv"));
        people = Files.writeString(csv.resolve("Person.csv"), PERSON +
                "2,2019.0,1,1,1\n2,2019.0,2,1,1\n2,2020.0,1,1,1\n2,2021.0,1,1,1");
        units = Files.writeString(csv.resolve("BenefitUnit.csv"), UNIT + "2,2019.0,1\n2,2020.0,1\n2,2021.0,1");
    }

    private CompletedRun snapshot() throws Exception {
        return new CompletedRun(UUID.randomUUID(), 2, 123, Instant.now(), directory,
                GUIParameterHistory.capture(model, collector));
    }

    private void expect(SimPathsVisualiserInputs.Status status) throws Exception {
        try (var inputs = SimPathsVisualiserInputs.open(snapshot())) {
            assertEquals(status, inputs.status());
            assertThrows(IllegalStateException.class, inputs::csvDirectory);
            assertTrue(StorageProtection.reasons(people).isEmpty());
            assertTrue(StorageProtection.reasons(units).isEmpty());
        }
    }

    @Test void earlierRunKeepsItsOwnSettingsAndClaimsDuringLaterBuilds() throws Exception {
        var earlier = snapshot();
        collector.setExportToCSV(false);
        model.setFixRandomSeed(false);
        assertEquals(606L, SimPathsVisualiserInputs.seed(earlier));
        assertEquals(123L, SimPathsVisualiserInputs.seed(snapshot()));
        expect(CSV_DISABLED);
        try (var inputs = SimPathsVisualiserInputs.open(earlier)) {
            assertEquals(AVAILABLE, inputs.status());
            assertEquals(directory.resolve("csv"), inputs.csvDirectory());
            assertFalse(StorageProtection.reasons(people).isEmpty());
            assertFalse(StorageProtection.reasons(units).isEmpty());
        }
        assertTrue(StorageProtection.reasons(people).isEmpty());
        assertTrue(StorageProtection.reasons(units).isEmpty());
        Files.delete(people);
        try (var inputs = SimPathsVisualiserInputs.open(earlier)) {
            assertEquals(PERSON_FILE_UNAVAILABLE, inputs.status());
        }
    }

    @Test void missingSettingsDoNotImplyDefaultExports() {
        var run = new CompletedRun(UUID.randomUUID(), 2, 123, Instant.now(), directory, List.of());
        try (var inputs = SimPathsVisualiserInputs.open(run)) {
            assertEquals(SETTINGS_UNAVAILABLE, inputs.status());
        }
    }

    @Test void disabledExportsAreIndependentEvenIfFilesExist() throws Exception {
        collector.setPersistPersons(false);
        expect(PERSON_EXPORT_DISABLED);
        collector.setPersistPersons(true);
        collector.setPersistBenefitUnits(false);
        expect(BENEFIT_UNIT_EXPORT_DISABLED);
    }

    @Test void initialYearAndEveryLaterYearAreRequired() throws Exception {
        model.setEndYear(2019);
        expect(NO_YEAR_AFTER_START);
        model.setEndYear(2021);
        collector.setDataDumpStartTime(1L);
        expect(INITIAL_YEAR_NOT_EXPORTED);
        collector.setDataDumpStartTime(0L);
        collector.setDataDumpTimePeriod(2.0);
        expect(NON_ANNUAL_EXPORT);
    }

    @Test void bothFilesMustHaveCompleteOrderedYearBlocks() throws Exception {
        for (String rows : List.of("", "2,2020,1\n2,2021,1", "2,2019,1\n2,2021,1",
                "2,2019,1\n2,2020,1", "2,2019,1\n2,2020,1\n2,2019,1\n2,2021,1",
                "2,2019,1\n2,2020.5,1\n2,2021,1", "2,2019,1\n2,2020,1\n2,2021,1\n2,2022,1")) {
            Files.writeString(units, UNIT + rows);
            expect(INCOMPLETE_YEARS);
        }
        Files.writeString(people, PERSON + "2,2019,1,1,1");
        Files.writeString(units, UNIT + "2,2019,1\n2,2020,1\n2,2021,1");
        expect(INCOMPLETE_YEARS);
    }

    @Test void wrongRunMalformedAndMissingFilesAreRejected() throws Exception {
        for (String text : List.of("", "run,time,other\n2,2019,1", UNIT + "1,2019,1",
                UNIT + "2,2019,1\n2,2020", UNIT + "2,bad,1", UNIT + "2,2019,1,2")) {
            Files.writeString(units, text);
            expect(INVALID_EXPORT);
        }
        Files.delete(units);
        expect(BENEFIT_UNIT_FILE_UNAVAILABLE);
        Files.createSymbolicLink(units, people);
        expect(BENEFIT_UNIT_FILE_UNAVAILABLE);
    }
}
