/* (C) Copyright 2026, by Ross Richardson
 * Check public example selection, private copies and the optional sample release comparison.
 * @author ross richardson
 */
package simpaths.experiment;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.*;
import java.nio.file.*;
import java.sql.DriverManager;
import java.util.*;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.io.TempDir;
import simpaths.model.SimPathsModel;
import simpaths.experiment.SimPathsPreparedDonors.Reuse;
import simpaths.model.enums.Country;
import static org.junit.jupiter.api.Assertions.*;
import static simpaths.experiment.SimPathsPreparedDefaults.*;

class SimPathsPreparedDefaultsTest {
    @TempDir Path root;
    private Path home, input, jar;
    private final List<List<String>> rows = List.of(List.of("policy.txt","2019","2019","Public"));
    private final Set<String> sources = Set.of("regression_files/reg_wages.xlsx", "alignment_files/alignment_targets_employment.xlsx",
             "model_parameters/economic_time_series.xlsx", "UKMOD/UKMODoutput/policy.txt",
            "InitialPopulations/population_initial_UK_2019.csv");
    private final SimPathsModel model = new SimPathsModel(Country.UK, 2019);

    @BeforeEach void fixture() throws Exception {
        home = Files.createDirectory(root.resolve("public"));
        input = Files.createDirectory(root.resolve("candidate"));
        jar = Files.writeString(root.resolve("app.jar"), "model");
        for (String name : sources) {
            Files.createDirectories(input.resolve(name).getParent());
            Files.writeString(input.resolve(name),"original");
        }
        try (var connection = DriverManager.getConnection("jdbc:h2:file:"+home.resolve("input"),"sa","");
             var statement = connection.createStatement()) {
            statement.execute("CREATE TABLE PROCESSED (ID INT)");
            for (String table : List.of("HOUSEHOLD_UK_2019","BENEFITUNIT_UK_2019","PERSON_UK_2019",
                    "DONORPERSON","DONORTAXUNIT","DONORPERSONPOLICY","DONORTAXUNITPOLICY"))
                statement.execute("CREATE TABLE "+table+" AS SELECT 1 AS ID");
        }
        Files.writeString(home.resolve("DatabaseCountryYear.xlsx"),"2019");
        Files.writeString(home.resolve("tax_donor_population_UK.csv"),"UK");
        Files.writeString(home.resolve(SAMPLE),"saved");
        economic(0, 1);
        receipt(hash(home.resolve(SAMPLE)));
    }

    private Path economic(int changeYear, double wage) throws IOException {
        var path = input.resolve(SimPathsUserDataStartup.ECONOMIC);
        try (var book = new org.apache.poi.xssf.usermodel.XSSFWorkbook(); var out = Files.newOutputStream(path)) {
            var sheet = book.createSheet("inflation");
            var header = sheet.createRow(0);
            header.createCell(0).setCellValue("Year");
            header.createCell(1).setCellValue("Value");
            for (int year = 2011; year <= 2027; year++) {
                var row = sheet.createRow(year - 2010);
                row.createCell(0).setCellValue(year);
                row.createCell(1).setCellValue(year == changeYear ? 101.5 : 100);
            }
            book.createSheet("wage_growth").createRow(1).createCell(1).setCellValue(wage);
            book.write(out);
        }
        return path;
    }

    private void receipt(String sample) throws Exception {
        var data = new Receipt(VERSION,2019,hash(jar),rows,hashes(input,sources),hashes(home,OUTPUTS),
                "missing",sample,parameters(model),
                SimPathsDonorInflation.read(input.resolve(SimPathsUserDataStartup.ECONOMIC), rows));
        new ObjectMapper().writeValue(home.resolve("receipt.json").toFile(),data);
    }

    @Test void separateSurveyReuseChecksInputsAndNeverInstallsOldArtifacts() throws Exception {
        var image = forYear(home,jar,2019,false);
        assertNotNull(image);
        assertFalse(image.matchesSchedule(List.of(List.of("policy.txt","2020","2019","Changed"))));
        Files.writeString(input.resolve("UKMOD/UKMODoutput/policy.txt"),"modified");
        assertFalse(image.stage(input,sources));
        var population = image.population();
        assertFalse(population.stage(input,2020,Long.MAX_VALUE));
        assertFalse(population.stage(input,2019,0));
        assertTrue(population.stage(input,2019,Long.MAX_VALUE));
        assertFalse(Files.isSameFile(home.resolve("input.mv.db"),input.resolve("input.mv.db")));
        assertFalse(Files.exists(input.resolve("tax_donor_population_UK.csv")));
        assertFalse(Files.exists(input.resolve("DatabaseCountryYear.xlsx")));
        var previous = SimPathsPreparedPopulation.installed(input,2019);
        var next = Files.createDirectory(root.resolve("next"));
        String survey = SimPathsPreparedPopulation.survey(2019);
        Files.createDirectories(next.resolve(survey).getParent());
        Files.writeString(next.resolve(survey),"modified");
        assertFalse(previous.stage(next,2019,Long.MAX_VALUE));
        assertFalse(population.stage(next,2019,Long.MAX_VALUE));
        Files.copy(input.resolve(survey),next.resolve(survey),StandardCopyOption.REPLACE_EXISTING);
        assertTrue(previous.stage(next,2019,Long.MAX_VALUE));
        Files.delete(next.resolve("input.mv.db"));
        Files.writeString(input.resolve("input.mv.db"),"corrupt");
        assertFalse(previous.stage(next,2019,Long.MAX_VALUE));
        assertFalse(Files.exists(next.resolve("input.mv.db")));
        Files.writeString(jar,"different model");
        assertNull(forYear(home,jar,2019,false));
    }

    @Test void replaceSurveyOnlyWhenAllDonorDependenciesMatch() throws Exception {
        var image = forModel(home,jar,true);
        var donors = image.donors();
        assertFalse(donors.lookup().matchesSample(model,input));
        Files.writeString(input.resolve(SimPathsPreparedPopulation.survey(2019)),"new survey");
        var path = input.resolve(SimPathsUserDataStartup.ECONOMIC);
        byte[] original = Files.readAllBytes(path);
        economic(2019, 1);
        assertEquals(Reuse.NONE,donors.stage(input,2019,rows,Long.MAX_VALUE));
        Files.write(path,original);
        assertEquals(Reuse.NONE,donors.stage(input,2019,List.of(List.of("policy.txt","2019","2020","Public")),Long.MAX_VALUE));
        assertEquals(Reuse.NONE,donors.stage(input,2019,List.of(List.of("policy.txt","2020","2019","Public")),Long.MAX_VALUE));
        var policy = input.resolve("UKMOD/UKMODoutput/policy.txt");
        Files.writeString(policy,"modified");
        assertEquals(Reuse.NONE,donors.stage(input,2019,rows,Long.MAX_VALUE));
        Files.writeString(policy,"original");
        Files.writeString(input.resolve("regression_files/reg_wages.xlsx"),"model only");
        assertEquals(Reuse.DONORS,donors.stage(input,2019,rows,Long.MAX_VALUE));
        assertFalse(Files.exists(input.resolve("DatabaseCountryYear.xlsx")));
        for (String name : List.of("input.mv.db","tax_donor_population_UK.csv")) {
            assertFalse(Files.isSameFile(home.resolve(name),input.resolve(name)));
            assertEquals(-1L,Files.mismatch(home.resolve(name),input.resolve(name)));
        }
        var previous = SimPathsPreparedDonors.installed(input,2019,rows,null);
        assertNull(previous.lookup());
        var next = Files.createDirectory(root.resolve("next"));
        for (String name : sources) {
            Files.createDirectories(next.resolve(name).getParent());
            Files.copy(input.resolve(name),next.resolve(name));
        }
        Files.move(next.resolve(SimPathsPreparedPopulation.survey(2019)),next.resolve(SimPathsPreparedPopulation.survey(2020)));
        assertEquals(Reuse.DONORS,previous.stage(next,2020,rows,Long.MAX_VALUE));
        assertTrue(Files.exists(next.resolve("tax_donor_population_UK.csv")));
    }

    @Test void economicEditRecalculatesOnlyFromVerifiedDonorRecords() throws Exception {
        var donors = forModel(home,jar,true).donors();
        String modified = hash(economic(2019, 1));
        var policy = input.resolve("UKMOD/UKMODoutput/policy.txt");
        Files.writeString(policy,"modified");
        assertEquals(Reuse.NONE,donors.stage(input,2019,rows,Long.MAX_VALUE));
        Files.writeString(policy,"original");
        assertEquals(Reuse.NONE,donors.stage(input,2020,rows,Long.MAX_VALUE));
        var changed = List.of(List.of("policy.txt","2019","2020","Public"));
        assertEquals(Reuse.NONE,donors.stage(input,2019,changed,Long.MAX_VALUE));
        var ambiguous = List.of(rows.getFirst(),List.of("policy.txt","2020","2019","Public"));
        var duplicate = new SimPathsPreparedDonors(donors.population(),ambiguous,donors.inputs(),donors.csvHash(),null,donors.inflation());
        assertEquals(Reuse.NONE,duplicate.stage(input,2019,ambiguous,Long.MAX_VALUE));
        assertEquals(Reuse.NONE,donors.stage(input,2019,rows,1));
        Files.writeString(home.resolve("tax_donor_population_UK.csv"),"XX");
        assertEquals(Reuse.NONE,donors.stage(input,2019,rows,Long.MAX_VALUE));
        Files.writeString(home.resolve("tax_donor_population_UK.csv"),"UK");
        assertEquals(Reuse.RECALCULATE,donors.stage(input,2019,rows,Long.MAX_VALUE));
        assertEquals(modified,hash(input.resolve(SimPathsUserDataStartup.ECONOMIC)));
        assertEquals(-1L,Files.mismatch(home.resolve("input.mv.db"),input.resolve("input.mv.db")));
        assertFalse(Files.exists(input.resolve("DatabaseCountryYear.xlsx")));
    }

    @Test void onlyRelevantInflationInvalidatesPreparedDonors() throws Exception {
        var image = forModel(home,jar,true);
        for (int year : List.of(2011, 2015, 2017, 2019)) {
            economic(year, 1);
            assertFalse(image.stage(input,sources));
        }
        for (int year : List.of(0, 2020, 2027)) {
            var path = economic(year, 2);
            var saved = hash(path);
            assertTrue(image.stage(input,sources));
            assertEquals(saved,hash(path));
            assertEquals(hashes(home,OUTPUTS),hashes(input,OUTPUTS));
            assertFalse(image.matchesSample(model,input));
            for (String output : OUTPUTS) Files.delete(input.resolve(output));
        }
        assertEquals(Reuse.BOTH,image.donors().stage(input,2019,rows,Long.MAX_VALUE));
        var previous = SimPathsPreparedDonors.installed(input,2019,rows,image);
        assertNotNull(previous.lookup());
        assertEquals(previous.inflation(),image.donors().inflation());
        Files.delete(input.resolve("input.mv.db"));
        Files.delete(input.resolve("tax_donor_population_UK.csv"));
        economic(2023,3);
        Files.writeString(input.resolve(SimPathsPreparedPopulation.survey(2019)),"changed survey");
        assertEquals(Reuse.DONORS,image.donors().stage(input,2019,rows,Long.MAX_VALUE));
    }

    @Test void useSystemYearEvenWhenUnsortedAndIncludeTheMatchingReferenceYear() throws Exception {
        var longSchedule = List.of(List.of("b.txt","2018","2026",""), List.of("a.txt","2030","2015",""));
        var shortSchedule = List.of(longSchedule.getLast());
        var file = economic(0, 1);
        var full = SimPathsDonorInflation.read(file, longSchedule);
        var shortSeries = SimPathsDonorInflation.read(file, shortSchedule);
        assertTrue(SimPathsDonorInflation.matches(full, economic(2027,1), longSchedule));
        assertFalse(SimPathsDonorInflation.matches(full, economic(2026,1), longSchedule));
        assertTrue(SimPathsDonorInflation.matches(shortSeries, economic(2018,1), shortSchedule));
        assertFalse(SimPathsDonorInflation.matches(shortSeries, economic(2017,1), shortSchedule));
        var extrapolated = List.of(List.of("b.txt","2020","2030",""));
        assertTrue(SimPathsDonorInflation.read(file,extrapolated).isEmpty());
        assertFalse(SimPathsDonorInflation.matches(Map.of(),file,extrapolated));
    }

    @Test void invalidInflationCannotReachInstallation() throws Exception {
        var image = forModel(home,jar,false);
        for (String edit : List.of("missing","base","duplicate","duplicateHeader","negative","formula","text","empty")) {
            var file = economic(0,1);
            try (var in = Files.newInputStream(file); var book = new org.apache.poi.xssf.usermodel.XSSFWorkbook(in)) {
                var sheet = book.getSheet("inflation");
                var row = sheet.getRow(5);
                switch (edit) {
                    case "missing" -> book.removeSheetAt(0);
                    case "base" -> sheet.removeRow(row);
                    case "duplicateHeader" -> sheet.getRow(0).createCell(2).setCellValue("Value");
                    case "duplicate" -> row.getCell(0).setCellValue(2016);
                    case "negative" -> row.getCell(1).setCellValue(-10);
                    case "formula" -> row.getCell(1).setCellFormula("1+2");
                    case "text" -> row.getCell(1).setCellValue("100");
                    case "empty" -> row.getCell(1).setBlank();
                }
                try (var out=Files.newOutputStream(file)) { book.write(out); }
            }
            assertThrows(IOException.class, () -> image.stage(input,sources), edit);
            for (String name : OUTPUTS) assertFalse(Files.exists(input.resolve(name)));
        }
    }

    @Test void discardIncompleteDonorCopiesAndRespectCombinedBudget() throws Exception {
        var donors = forModel(home,jar,false).donors();
        Files.writeString(input.resolve(SimPathsPreparedPopulation.survey(2019)),"changed");
        var db = home.resolve("input.mv.db");
        var csv = home.resolve("tax_donor_population_UK.csv");
        assertEquals(Reuse.NONE,donors.stage(input,2019,rows,Files.size(db)+Files.size(csv)-1));
        assertFalse(Files.exists(input.resolve(csv.getFileName())));
        Files.writeString(csv,"XX");
        assertEquals(Reuse.NONE,donors.stage(input,2019,rows,Long.MAX_VALUE));
        Files.delete(csv);
        assertEquals(Reuse.NONE,donors.stage(input,2019,rows,Long.MAX_VALUE));
        Files.createSymbolicLink(csv,Files.writeString(root.resolve("outside"),"UK"));
        assertEquals(Reuse.NONE,donors.stage(input,2019,rows,Long.MAX_VALUE));
        Files.delete(csv);
        Files.writeString(csv,"UK");
        Files.writeString(db,"bad");
        assertEquals(Reuse.NONE,donors.stage(input,2019,rows,Long.MAX_VALUE));
        for (String name : OUTPUTS) assertFalse(Files.exists(input.resolve(name)));
    }

    @Test void nonemptyProcessedTableDisqualifiesPopulationEvenWithMatchingHashes() throws Exception {
        try (var connection = DriverManager.getConnection("jdbc:h2:file:"+home.resolve("input"),"sa","");
             var statement = connection.createStatement()) {
            statement.execute("INSERT INTO PROCESSED VALUES(1)");
        }
        receipt(null);
        var donors = forModel(home,jar,false).donors();
        assertEquals(Reuse.NONE,donors.stage(input,2020,rows,Long.MAX_VALUE));
        assertFalse(Files.exists(input.resolve("tax_donor_population_UK.csv")));
        assertFalse(forYear(home,jar,2019,false).population().stage(input,2019,Long.MAX_VALUE));
        assertFalse(Files.exists(input.resolve("input.mv.db")));
    }

    @Test void onlyPublicExamplesAreCandidatesRegardlessOfWorkbookSelection() throws Exception {
        var provider = new SimPathsUserDataStartup(input, root.resolve("work"));
        for (boolean restore : List.of(true, false)) {
            assertTrue(provider.defaultsRequested(Map.of("populationSource","examples","ukmodSource","examples","useSuppliedWorkbooks",restore)));
            assertFalse(provider.defaultsRequested(Map.of("populationSource","uploads","ukmodSource","uploads","useSuppliedWorkbooks",restore)));
        }
        provider.upload("EUROMODoutput/policy.txt",new ByteArrayInputStream(
                String.join("\t", simpaths.data.Parameters.DONOR_POLICY_VARIABLES).getBytes()));
        assertTrue(provider.defaultsRequested(Map.of("populationSource","examples","ukmodSource","examples")));
        assertFalse(provider.defaultsRequested(Map.of("populationSource","uploads","ukmodSource","uploads")));
    }

    @Test void modelEditsReuseDatabaseAndPreserveTheEditedFilesButInvalidateSavedSample() throws Exception {
        var defaults = find(home,jar,2019,rows,true);
        for (String name : List.of("regression_files/reg_wages.xlsx","alignment_files/alignment_targets_employment.xlsx")) {
            try (var book = new org.apache.poi.xssf.usermodel.XSSFWorkbook();
                    var out = Files.newOutputStream(input.resolve(name))) {
                book.createSheet("Parameters").createRow(0).createCell(0).setCellValue(0.125);
                book.write(out);
            }
            var edited = hashes(input,sources);
            assertTrue(defaults.stage(input,sources));
            assertEquals(edited,hashes(input,sources));
            assertEquals(hashes(home,OUTPUTS),hashes(input,OUTPUTS));
            assertFalse(defaults.matchesSample(model,input));
            for (String output : OUTPUTS) Files.delete(input.resolve(output));
        }
    }

    @Test void changedModelWorkbookStillRequiresWorkbookValidation() throws Exception {
        var defaults = find(home,jar,2019,rows,false);
        Files.writeString(input.resolve("regression_files/reg_wages.xlsx"),"invalid");
        assertThrows(IOException.class, () -> defaults.stage(input,sources));
        for (String output : OUTPUTS) assertFalse(Files.exists(input.resolve(output)));
    }

    @Test void exactDefaultsInstallIndependentWritableCopies() throws Exception {
        var defaults = find(home,jar,2019,rows,false);
        assertNotNull(defaults);
        assertTrue(defaults.stage(input,sources));
        for (String name : OUTPUTS) {
            assertFalse(Files.isSameFile(input.resolve(name), home.resolve(name)));
            assertEquals(-1L, Files.mismatch(input.resolve(name),home.resolve(name)));
            assertTrue(Files.isWritable(input.resolve(name)));
        }
        assertFalse(defaults.lookupAvailable());
    }

    @Test void rejectDifferentJarYearScheduleAndMalformedReceipt() throws Exception {
        assertNull(find(home,jar,2021,rows,false));
        assertNull(find(home,jar,2019,List.of(List.of("policy.txt","2019","2020","Public")),false));
        Files.writeString(jar,"other");
        assertNull(find(home,jar,2019,rows,false));
        Files.writeString(home.resolve("receipt.json"),"broken");
        assertNull(find(home,jar,2019,rows,false));
    }

    @Test void sameLengthEditsAndIncompleteArtifactsNeverReachInstallation() throws Exception {
        var defaults = find(home,jar,2019,rows,false);
        for (String name : List.of("InitialPopulations/population_initial_UK_2019.csv", "UKMOD/UKMODoutput/policy.txt")) {
            Path selected = input.resolve(name);
            var time = Files.getLastModifiedTime(selected);
            Files.writeString(selected,"modified");
            Files.setLastModifiedTime(selected,time);
            assertFalse(defaults.stage(input,sources));
            Files.writeString(selected,"original");
        }
        assertFalse(defaults.stage(input,Set.of("regression_files/reg_wages.xlsx")));
        Files.writeString(home.resolve("tax_donor_population_UK.csv"),"bad");
        assertFalse(defaults.stage(input,sources));
        for (String name : OUTPUTS) assertFalse(Files.exists(input.resolve(name)));
        Files.delete(home.resolve("input.mv.db"));
        assertFalse(defaults.stage(input,sources));
    }

    @Test void sampleRequiresBothReleaseAndRuntimeApproval() throws Exception {
        assertNull(find(home,jar,2019,rows,false).sampleFor(model,input,root));
        var defaults = find(home,jar,2019,rows,true);
        String selected = defaults.sampleFor(model,input,root);
        assertNotNull(selected);
        assertFalse(Files.isSameFile(home.resolve(SAMPLE),Path.of(selected+".mv.db")));
        assertEquals(selected,defaults.sampleFor(model,input,root));
        Files.writeString(home.resolve(SAMPLE),"wrong");
        assertNull(find(home,jar,2019,rows,true).sampleFor(model,input,root));
        receipt(null);
        assertNull(find(home,jar,2019,rows,true).sampleFor(model,input,root));
    }

    @Test void recheckEffectiveParametersAndWorkbooksOnEveryBuild() throws Exception {
        var defaults = find(home,jar,2019,rows,true);
        assertTrue(defaults.matchesSample(model,input));
        model.setRandomSeedIfFixed(607L);
        assertFalse(defaults.matchesSample(model,input));
        model.setRandomSeedIfFixed(606L);
        model.setFixRandomSeed(false);
        assertFalse(defaults.matchesSample(model,input));
        model.setFixRandomSeed(true);
        model.setPopSize(20000);
        assertFalse(defaults.matchesSample(model,input));
        model.setPopSize(50000);
        model.setUseWeights(true);
        assertFalse(defaults.matchesSample(model,input));
        model.setUseWeights(false);
        assertTrue(defaults.matchesSample(model,input));
        Files.writeString(input.resolve("regression_files/reg_wages.xlsx"),"modified");
        assertFalse(defaults.matchesSample(model,input));
        Files.writeString(input.resolve("regression_files/reg_wages.xlsx"),"original");
        model.setMaxAge(90);
        assertFalse(defaults.matchesSample(model,input));
    }

    @Test void releaseCheckKeepsSeedOrderCoverageAndBenefitFlags() throws Exception {
        Path csv = root.resolve("Person.csv");
        Files.writeString(csv,"time,demEnterSample,flag\n2019,InputData,true\n2020,InputData,false\n");
        String ordinary = SimPathsSampleCheck.export(csv,false,2019,2020);
        assertThrows(IOException.class,()->SimPathsSampleCheck.export(csv,true,2019,2020));
        Files.writeString(csv,"flag,time,demEnterSample\ntrue,2019,ProcessedInputData\nfalse,2020,ProcessedInputData\n");
        assertEquals(ordinary,SimPathsSampleCheck.export(csv,true,2019,2020));
        assertThrows(IOException.class,()->SimPathsSampleCheck.export(csv,true,2019,2021));
        Files.writeString(csv,Files.readString(csv).replace("false","true"));
        String changed = SimPathsSampleCheck.export(csv,true,2019,2020);
        assertNotEquals(ordinary,changed);
        var settings = parameters(model);
        var baseline = new SimPathsSampleCheck.Result(settings,"initial",Map.of("Person",ordinary));
        var save = new SimPathsSampleCheck.Result(settings,"initial",Map.of());
        var different = new SimPathsSampleCheck.Result(settings,"initial",Map.of("Person",changed));
        var reordered = new SimPathsSampleCheck.Result(settings,"other",baseline.exports());
        assertEquals(settings,SimPathsSampleCheck.compare(2019,baseline,save,baseline));
        assertThrows(IOException.class,()->SimPathsSampleCheck.compare(2019,baseline,save,different));
        assertThrows(IOException.class,()->SimPathsSampleCheck.compare(2019,baseline,save,reordered));
    }
}
