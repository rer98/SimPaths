/* (C) Copyright 2026, by Ross Richardson
 * User-data review, profile limits and transactional input installation tests.
 * @author ross richardson
 */
package simpaths.experiment;
import java.nio.file.*;
import java.io.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import microsim.input.InputEditingPolicy;
import static org.junit.jupiter.api.Assertions.*;
class SimPathsUserDataStartupTest {
    @TempDir Path root;
    Map<String,Object> request() { return Map.of("populationSource","uploads","ukmodSource","uploads","year","2019","schedule",List.of(List.of("policy_2019.txt","2019","2019","Uploaded scenario"))); }
    @Test void uploadedDataReviewNeverCopiesTrainingOrMutatesActiveFiles() throws Exception {
        Path input = root.resolve("input"); Files.createDirectories(input.resolve("EUROMODoutput/training"));
        Files.writeString(input.resolve("EUROMODpolicySchedule.xlsx"),"original user schedule");
        Files.writeString(input.resolve("EUROMODoutput/training/EUROMODpolicySchedule.xlsx"),"training schedule");
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request()));
        startup.upload("InitialPopulations/population_initial_UK_2019.csv",new ByteArrayInputStream(String.join(",", java.util.stream.Stream.of(simpaths.data.Parameters.PERSON_VARIABLES_INITIAL,
                simpaths.data.Parameters.BENEFIT_UNIT_VARIABLES_INITIAL, simpaths.data.Parameters.HOUSEHOLD_VARIABLES_INITIAL)
                .flatMap(Arrays::stream).distinct().toList()).getBytes()));
        try (var book = new org.apache.poi.xssf.usermodel.XSSFWorkbook()) {
            var sheet = book.createSheet("Names");
            var header = sheet.createRow(0); header.createCell(0).setCellValue("Country"); header.createCell(1).setCellValue("Variable");
            var row = sheet.createRow(1); row.createCell(0).setCellValue(simpaths.model.enums.Country.UK.getCountryName()); row.createCell(1).setCellValue("unit_id");
            try (var out = Files.newOutputStream(input.resolve("system_bu_names.xlsx"))) { book.write(out); }
        }
        var donorColumns = new LinkedHashSet<>(Arrays.asList(simpaths.data.Parameters.DONOR_STATIC_VARIABLES));
        donorColumns.add("unit_id"); donorColumns.addAll(Arrays.asList(simpaths.data.Parameters.DONOR_POLICY_VARIABLES));
        startup.upload("EUROMODoutput/policy_2019.txt",new ByteArrayInputStream((String.join("\t", donorColumns)+"\n").getBytes()));
        var review = startup.reviewRequest(request());
        assertEquals(2019,review.get("year"));
        assertEquals(review,startup.reviewRequest(Map.of("source","uploads","year","2019","schedule",request().get("schedule"))));
        assertEquals("original user schedule",Files.readString(input.resolve("EUROMODpolicySchedule.xlsx")));
        assertFalse(Files.exists(input.resolve("input.mv.db")));
        assertThrows(IllegalArgumentException.class,startup::validateBuild);
        assertThrows(IllegalArgumentException.class, () -> startup.upload("EUROMODpolicySchedule.xlsx",InputStream.nullInputStream()));
        assertThrows(IllegalArgumentException.class, () -> startup.upload("../input.mv.db",InputStream.nullInputStream()));
        startup.discardUploads();
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request()));
    }
    private Path examples(int year) throws IOException {
        Path input = root.resolve("input");
        Path policies = Files.createDirectories(input.resolve("EUROMODoutput/training"));
        try (var book = new org.apache.poi.xssf.usermodel.XSSFWorkbook()) {
            var sheet = book.createSheet("Data");
            var header = sheet.createRow(0);
            header.createCell(0).setCellValue("Country"); header.createCell(1).setCellValue("Year");
            var row = sheet.createRow(1);
            row.createCell(0).setCellValue("UK"); row.createCell(1).setCellValue(year);
            try (var out = Files.newOutputStream(policies.resolve("DatabaseCountryYear.xlsx"))) { book.write(out); }
        }
        SimPathsUserDataStartup.writeSchedule(policies.resolve("EUROMODpolicySchedule.xlsx"),
                List.of(List.of("policy.txt","2020","2020","Example")));
        Files.writeString(policies.resolve("policy.txt"), String.join("\t",simpaths.data.Parameters.DONOR_POLICY_VARIABLES)+"\n");
        var headers = java.util.stream.Stream.of(simpaths.data.Parameters.PERSON_VARIABLES_INITIAL,
                simpaths.data.Parameters.BENEFIT_UNIT_VARIABLES_INITIAL,simpaths.data.Parameters.HOUSEHOLD_VARIABLES_INITIAL)
                .flatMap(Arrays::stream).distinct().toList();
        Files.writeString(Files.createDirectories(input.resolve("InitialPopulations/training"))
                .resolve("population_initial_UK_"+year+".csv"), String.join(",",headers)+"\n");
        return input;
    }
    @Test void bundledSurveyWithUploadedPoliciesRequiresTheSelectedFilesAndMatchingYear() throws Exception {
        Path input = examples(2019);
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        startup.initialiseExamples();
        var selection = new HashMap<>(startup.defaultsRequest());
        selection.put("ukmodSource","uploads");
        assertFalse(startup.defaultsRequested(selection));
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
        String donor = "EUROMODoutput/policy.txt";
        startup.upload(donor,new ByteArrayInputStream((String.join("\t",simpaths.data.Parameters.DONOR_POLICY_VARIABLES)+"\n").getBytes()));
        var files = startup.selectedFiles(selection);
        assertEquals(root.resolve("stage/uploads").resolve(donor), files.get(donor));
        assertEquals(input.resolve("InitialPopulations/training/population_initial_UK_2019.csv"),
                files.get(SimPathsPreparedPopulation.survey(2019)));
        selection.put("year","2020");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
    }

    @Test void everySourcePairUsesOnlyItsSelectedFilesEvenWhenNamesCoincide() throws Exception {
        Path input = examples(2019), work = root.resolve("stage");
        var startup = new SimPathsUserDataStartup(input,work);
        startup.initialiseExamples();
        String donor = "EUROMODoutput/policy.txt";
        String csv = SimPathsPreparedPopulation.survey(2019);
        var survey = input.resolve("InitialPopulations/training/population_initial_UK_2019.csv");
        var policy = input.resolve("EUROMODoutput/training/policy.txt");
        startup.upload(csv,new ByteArrayInputStream(Files.readAllBytes(survey)));
        startup.upload(donor,new ByteArrayInputStream(Files.readAllBytes(policy)));
        var selection = new HashMap<>(startup.defaultsRequest());
        for (String population : List.of("uploads","examples")) {
            for (String ukmod : List.of("uploads","examples")) {
                selection.put("populationSource",population);
                selection.put("ukmodSource",ukmod);
                var files = startup.selectedFiles(selection);
                assertEquals(population.equals("examples") ? survey : work.resolve("uploads").resolve(csv), files.get(csv));
                assertEquals(ukmod.equals("examples") ? policy : work.resolve("uploads").resolve(donor), files.get(donor));
                var review = startup.reviewRequest(selection);
                assertEquals(population,review.get("populationSource"));
                assertEquals(ukmod,review.get("ukmodSource"));
                assertEquals(population.equals("examples") && ukmod.equals("examples"),startup.defaultsRequested(selection));
            }
        }
        selection.put("source","uploads");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
        selection.remove("source");
        selection.put("populationSource","unknown");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
        selection.remove("populationSource");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
    }

    @Test void uploadedSurveyCanHaveItsOwnYearWithSuppliedPolicies() throws Exception {
        Path input = examples(2021);
        var startup = new SimPathsUserDataStartup(input,root.resolve("stage"));
        startup.initialiseExamples();
        var selection = new HashMap<>(startup.defaultsRequest());
        selection.put("populationSource","uploads");
        selection.put("year","2019");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
        startup.upload(SimPathsPreparedPopulation.survey(2019),new ByteArrayInputStream(Files.readAllBytes(
                input.resolve("InitialPopulations/training/population_initial_UK_2021.csv"))));
        assertEquals(2019,startup.reviewRequest(selection).get("year"));
        assertEquals(input.resolve("EUROMODoutput/training/policy.txt"),startup.selectedFiles(selection).get("EUROMODoutput/policy.txt"));
        Files.delete(input.resolve("EUROMODoutput/training/policy.txt"));
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
    }

    @Test void scheduleExplainsDifferentYearsAndOnlyOmitsBlankStartYears() throws Exception {
        var startup = new SimPathsUserDataStartup(examples(2019),root.resolve("stage"));
        var table = (Map<?,?>)startup.describe().get("table");
        var columns = (List<?>)table.get("columns");
        assertTrue(((Map<?,?>)columns.get(1)).get("help").toString().contains("Leave blank"));
        assertTrue(((Map<?,?>)columns.get(2)).get("help").toString().contains("inflation"));
        var delayed = List.of("uk_2026_std.txt","2028","2026","Delayed introduction");
        assertEquals(List.of(delayed),startup.schedule(Map.of("schedule",List.of(
                List.of("uk_2025_std.txt","","2025","Omitted"),delayed))));
    }

    @Test void restoresOnlySuppliedModelWorkbooksAndKeepsGuideSeparate() throws Exception {
        Path input = examples(2019);
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        Path guide = Files.writeString(input.resolve("FILE_DESCRIPTIONS.md"), "- Model assumptions");
        var book = input.resolve("reg_wages.xlsx");
        Files.copy(input.resolve("EUROMODoutput/training/DatabaseCountryYear.xlsx"), book);
        for (var name : SimPathsUserDataStartup.PREPARATION_WORKBOOKS) Files.copy(book, input.resolve(name));
        startup.initialiseExamples();
        assertEquals("- Model assumptions", startup.describe().get("inputGuide"));
        assertNotNull(SimPathsUserDataStartup.readOnlyReason(guide.getFileName().toString(),new InputEditingPolicy.State(false,false)));
        var session = new microsim.web.server.WebStartupSession(startup);
        for (var name : List.of("../reg_wages.xlsx", "sub/reg_wages.xlsx", "system_bu_names.xlsx",
                "economic_time_series.xlsx", "EUROMODpolicySchedule.xlsx", "unknown.xlsx", "FILE_DESCRIPTIONS.md"))
            assertNull(session.originalWorkbook(name));
        var original = session.originalWorkbook("reg_wages.xlsx");
        byte[] expected = Files.readAllBytes(book);
        Files.writeString(book,"replaced");
        assertNotEquals(-1L, Files.mismatch(original,book));
        session.buildStarting();
        try (var stream = Files.newInputStream(session.originalWorkbook("reg_wages.xlsx"))) {
            microsim.web.server.InputFileUtils.replaceInputFile(book.toFile(),stream);
        }
        assertArrayEquals(expected,Files.readAllBytes(book));
        assertEquals(-1L, Files.mismatch(original,book));
    }

    @Test void startupOnlyOffersPreparationWorkbooksAndModelWorkbooksRemainEditable() throws Exception {
        Path input = examples(2019);
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        var books = List.of("system_bu_names.xlsx", "economic_time_series.xlsx");
        for (String name : books) Files.writeString(input.resolve(name),"original");
        startup.initialiseExamples();
        var uploads = (List<?>) startup.describe().get("uploads");
        var spec = (Map<?,?>) uploads.stream().filter(o -> "workbooks".equals(((Map<?,?>) o).get("id")))
                .findFirst().orElseThrow();
        assertEquals(".xlsx", spec.get("accept"));
        var example = input.resolve("EUROMODoutput/training/DatabaseCountryYear.xlsx");
        for (String name : books) {
            assertTrue(spec.get("label").toString().contains(name));
            try (var stream = Files.newInputStream(example)) { startup.upload(name,stream); }
            assertEquals(-1L, Files.mismatch(example,startup.selectedFiles(startup.defaultsRequest()).get(name)));
        }
        for (String name : List.of("reg_wages.xlsx","alignment_targets_employment.xlsx")) {
            Files.copy(example,input.resolve(name));
            assertFalse(spec.get("label").toString().contains(name));
            try (var stream = Files.newInputStream(example)) {
                var error = assertThrows(IllegalArgumentException.class, () -> startup.upload(name,stream));
                assertTrue(error.getMessage().contains("Input Files"));
            }
            assertNull(SimPathsUserDataStartup.readOnlyReason(name,new InputEditingPolicy.State(false,false)));
        }
        assertEquals(books.stream().sorted().toList(),startup.describe().get("candidateFiles"));
    }

    @Test void missingPopulationDoesNotOfferDefaultsOrSilentlyChooseAnotherYear() throws Exception {
        Path input = examples(2021);
        Path population = input.resolve("InitialPopulations/training/population_initial_UK_2021.csv");
        Files.move(population, population.resolveSibling("population_initial_UK_2019.csv"));
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        startup.initialiseExamples();
        assertFalse(startup.describe().containsKey("defaults"));
        var request = new HashMap<>(request());
        request.put("populationSource","examples");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request));
    }
    @Test void defaultsUseMetadataAndOriginalWorkbooksWithoutChangingActiveInputsOnReview() throws Exception {
        Path input = examples(2021);
        Path workbook = input.resolve("reg_wages.xlsx");
        Files.writeString(workbook,"original");
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        startup.initialiseExamples();
        var definition = startup.describe();
        assertEquals(List.of(), definition.get("choices"));
        assertFalse(startup.workbooksModified());
        assertEquals(Map.of("populationSource","examples","ukmodSource","examples","year","2021","useSuppliedWorkbooks",true), definition.get("defaults"));
        var selection = new HashMap<String,Object>();
        ((Map<?,?>)definition.get("defaults")).forEach((k,v)->selection.put((String)k,v));
        selection.put("schedule", ((Map<?,?>)definition.get("table")).get("exampleRows"));
        Files.writeString(workbook,"modified after startup");
        assertTrue(startup.workbooksModified());
        var review = startup.reviewRequest(selection);
        assertEquals(2021,review.get("year"));
        assertTrue(((Map<?,?>)review.get("files")).get("reg_wages.xlsx").toString().startsWith("8:"));
        assertEquals("modified after startup", Files.readString(workbook));
        assertFalse(Files.exists(input.resolve("input.mv.db")));
        assertThrows(IllegalArgumentException.class, startup::validateBuild);
        selection.put("useSuppliedWorkbooks",false);
        var active = startup.reviewRequest(selection);
        assertNotEquals(active.get("files"), review.get("files"));
        selection.remove("useSuppliedWorkbooks");
        assertEquals(active, startup.reviewRequest(selection));
        Files.writeString(workbook,"original");
        assertFalse(startup.workbooksModified());
        Files.writeString(input.resolve("economic_time_series.xlsx"),"changed");
        assertTrue(startup.workbooksModified());
        selection.put("useSuppliedWorkbooks","true");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
        selection.put("year","2019");selection.remove("useSuppliedWorkbooks");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
    }
    @Test void userProfileFollowsModelDefaults() {
        var model = new simpaths.model.SimPathsModel(simpaths.model.enums.Country.UK, 2021);
        var profile = SimPathsStartupConfig.userData(2021);
        assertEquals(model.getPopSize(),profile.populationSize());
        assertEquals(model.getEndYear(),profile.endYear());
        assertEquals(model.getRandomSeedIfFixed(),profile.seed());
        assertEquals(2021,profile.startYear());
        assertFalse(profile.training());
    }
    @Test void userProfileDoesNotInheritTrainingEndYearCeiling() {
        var user = SimPathsStartupConfig.userData(2019);
        assertDoesNotThrow(() -> user.validateBuildParameters(Map.of("endYear",2040)));
        assertThrows(IllegalArgumentException.class, () -> user.validateBuildParameters(Map.of("endYear",2018)));
        assertThrows(IllegalArgumentException.class, () -> SimPathsStartupConfig.quickStart().validateBuildParameters(Map.of("endYear",2040)));
        assertNotNull(SimPathsUserDataStartup.readOnlyReason("EUROMODpolicySchedule.xlsx",new InputEditingPolicy.State(false,true)));
        assertNull(SimPathsUserDataStartup.readOnlyReason("economic_time_series.xlsx",new InputEditingPolicy.State(false,true)));
    }
    @Test void failedInstallationRestoresOriginalFiles() throws Exception {
        Path input = root.resolve("input"), candidate = root.resolve("candidate"), backup = root.resolve("backup");
        Files.createDirectories(input.resolve("z")); Files.createDirectories(candidate);
        Files.writeString(input.resolve("a"),"original"); Files.writeString(candidate.resolve("a"),"replacement");
        Files.writeString(candidate.resolve("z"),"cannot replace directory");
        assertThrows(IOException.class, () -> SimPathsUserDataPreparation.install(candidate,input,backup));
        assertEquals("original",Files.readString(input.resolve("a")));
        assertTrue(Files.isDirectory(input.resolve("z")));
    }
    @Test void failedWorkerLeavesActiveInputsUntouchedAndRemovesAttempt() throws Exception {
        org.junit.jupiter.api.Assumptions.assumeTrue(Files.getFileStore(root).getUsableSpace() > (3L<<30));
        Path input = root.resolve("input"), stage = root.resolve("stage"); Files.createDirectories(input);
        Path bad = root.resolve("economic_time_series.xlsx"); Files.writeString(bad,"not a workbook");
        Files.writeString(input.resolve("input.mv.db"),"existing database");
        Files.writeString(input.resolve("EUROMODpolicySchedule.xlsx"),"existing schedule");
        var messages = new java.util.concurrent.CopyOnWriteArrayList<String>();
        assertThrows(IOException.class, () -> SimPathsUserDataPreparation.run(input,stage,Map.of("economic_time_series.xlsx",bad),
                List.of(List.of("policy_2019.txt","2019","2019","Example")),2019,messages::add));
        assertTrue(messages.stream().anyMatch(m -> m.contains("Preparation failed while checking files")), messages.toString());
        assertEquals("existing database",Files.readString(input.resolve("input.mv.db")));
        assertEquals("existing schedule",Files.readString(input.resolve("EUROMODpolicySchedule.xlsx")));
        try (var files = Files.list(stage)) { assertEquals(0,files.count()); }
    }
}
