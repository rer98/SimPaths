/* (C) Copyright 2026, by Ross Richardson
 * User-data review, profile limits and transactional input installation tests.
 * @author ross richardson
 */
package simpaths.experiment;

import microsim.web.server.StartupErrors;
import java.nio.file.*;
import java.io.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import microsim.input.InputEditingPolicy;
import static org.junit.jupiter.api.Assertions.*;
class SimPathsUserDataStartupTest {
    @TempDir Path root;
    Map<String,Object> request() { return Map.of("populationSource","uploads","ukmodSource","uploads","year","2019","schedule",List.of(List.of("policy_2019.txt","2019","2015","Uploaded scenario"))); }
    @Test void uploadedDataReviewNeverCopiesTrainingOrMutatesActiveFiles() throws Exception {
        Path input = root.resolve("input"); Files.createDirectories(input.resolve("UKMOD/UKMODoutput/training"));
        Files.writeString(input.resolve("UKMOD/UKMODpolicySchedule.xlsx"),"original user schedule");
        Files.writeString(input.resolve("UKMOD/UKMODoutput/training/UKMODpolicySchedule.xlsx"),"training schedule");
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request()));
        startup.upload("InitialPopulations/population_initial_UK_2019.csv",new ByteArrayInputStream(String.join(",", java.util.stream.Stream.of(simpaths.data.Parameters.PERSON_VARIABLES_INITIAL,
                simpaths.data.Parameters.BENEFIT_UNIT_VARIABLES_INITIAL, simpaths.data.Parameters.HOUSEHOLD_VARIABLES_INITIAL)
                .flatMap(Arrays::stream).distinct().toList()).getBytes()));
        var donorColumns = new LinkedHashSet<>(Arrays.asList(simpaths.data.Parameters.DONOR_STATIC_VARIABLES));
        donorColumns.addAll(Arrays.asList(simpaths.data.Parameters.DONOR_POLICY_VARIABLES));
        startup.upload("EUROMODoutput/policy_2019.txt",new ByteArrayInputStream((String.join("\t", donorColumns)+"\n").getBytes()));
        var review = startup.reviewRequest(request());
        assertEquals(2019,review.get("year"));
        assertEquals(review,startup.reviewRequest(Map.of("source","uploads","year","2019","schedule",request().get("schedule"))));
        assertEquals("original user schedule",Files.readString(input.resolve("UKMOD/UKMODpolicySchedule.xlsx")));
        assertFalse(Files.exists(input.resolve("input.mv.db")));
        assertThrows(IllegalArgumentException.class,startup::validateBuild);
        assertThrows(IllegalArgumentException.class, () -> startup.upload("UKMOD/UKMODpolicySchedule.xlsx",InputStream.nullInputStream()));
        assertThrows(IllegalArgumentException.class, () -> startup.upload("../input.mv.db",InputStream.nullInputStream()));
        startup.discardUploads();
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request()));
    }
    private Path examples(int year) throws IOException {
        Path input = root.resolve("input");
        Files.createDirectories(input.resolve("regression_files"));
        Files.createDirectories(input.resolve("model_parameters"));
        Files.createDirectories(input.resolve("alignment_files"));
        Path policies = Files.createDirectories(input.resolve("UKMOD/UKMODoutput/training"));
        try (var book = new org.apache.poi.xssf.usermodel.XSSFWorkbook()) {
            var sheet = book.createSheet("Data");
            var header = sheet.createRow(0);
            header.createCell(0).setCellValue("Country"); header.createCell(1).setCellValue("Year");
            var row = sheet.createRow(1);
            row.createCell(0).setCellValue("UK"); row.createCell(1).setCellValue(2019); // UKMOD metadata predates the released training survey.
            try (var out = Files.newOutputStream(policies.resolve("DatabaseCountryYear.xlsx"))) { book.write(out); }
        }
        SimPathsUserDataStartup.writeSchedule(policies.resolve("UKMODpolicySchedule.xlsx"),
                List.of(List.of("policy.txt","2020","2015","Example")));
        Files.writeString(policies.resolve("policy.txt"), String.join("\t",simpaths.data.Parameters.DONOR_POLICY_VARIABLES)+"\n");
        var headers = java.util.stream.Stream.of(simpaths.data.Parameters.PERSON_VARIABLES_INITIAL,
                simpaths.data.Parameters.BENEFIT_UNIT_VARIABLES_INITIAL,simpaths.data.Parameters.HOUSEHOLD_VARIABLES_INITIAL)
                .flatMap(Arrays::stream).distinct().toList();
        Files.writeString(Files.createDirectories(input.resolve("InitialPopulations/training"))
                .resolve("training_population_initial_UK_"+year+".csv"), String.join(",",headers)+"\n");
        return input;
    }
    @Test void filenameChoicesIncludeUnscheduledTrainingFilesAndKeepUploadsSeparate() throws Exception {
        Path input = examples(2019);
        Path training = input.resolve("UKMOD/UKMODoutput/training");
        Path original = training.resolve("policy.txt");
        Files.copy(original, training.resolve("extra_2015.txt"));
        Files.copy(original, training.resolve("bad name.txt"));
        Files.copy(original, training.resolve("notes.csv"));
        Files.createDirectory(training.resolve("folder.txt"));
        Files.createSymbolicLink(training.resolve("linked.txt"), original);
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        startup.initialiseExamples();
        try (var body = Files.newInputStream(original)) {
            startup.upload("EUROMODoutput/uploaded.txt", body);
        }
        var definition = startup.describe();
        var table = (Map<?,?>) definition.get("table");
        var filename = (Map<?,?>) ((List<?>) table.get("columns")).getFirst();
        assertEquals(List.of("extra_2015.txt", "policy.txt"), filename.get("bundledFiles"));
        assertEquals(List.of("EUROMODoutput/uploaded.txt"), definition.get("candidateFiles"));
        var selection = new HashMap<>(startup.defaultsRequest());
        selection.put("schedule",List.of(List.of("extra_2015.txt", "2015", "2015", "")));
        assertDoesNotThrow(() -> startup.reviewRequest(selection));
        selection.put("ukmodSource","uploads");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
    }

    @Test void reviewAndPrivateCopiesCheckPersonOrderBeforeReplacingAnything() throws Exception {
        Path input = examples(2019), stage = root.resolve("stage");
        Path active = Files.writeString(input.resolve("input.mv.db"), "saved");
        Path schedule = Files.writeString(input.resolve("UKMOD/UKMODpolicySchedule.xlsx"), "original");
        String names = String.join("\t",simpaths.data.Parameters.DONOR_POLICY_VARIABLES);
        String values = "9\t".repeat(simpaths.data.Parameters.DONOR_POLICY_VARIABLES.length - 1) + "9";
        Files.writeString(input.resolve("UKMOD/UKMODoutput/training/policy.txt"),
                "idperson\t"+names+"\r\n372701\t"+values+"\r\n372702\t"+values);
        var startup = new SimPathsUserDataStartup(input,stage);
        startup.initialiseExamples();
        var request = new HashMap<>(startup.defaultsRequest());
        request.put("ukmodSource","mixed");
        request.put("policySources", Map.of("policy.txt","examples","reform.txt","uploads"));
        request.put("schedule",List.of(List.of("reform.txt","2028","2026","Later"),
                List.of("policy.txt","2015","2015","Original")));
        String upload = "EUROMODoutput/reform.txt";
        String later = names+"\tidperson\n"+values+"\t0372701\n"+values+"\t";
        startup.upload(upload,new ByteArrayInputStream((later+"372702").getBytes()));
        startup.reviewRequest(request);
        startup.upload(upload,new ByteArrayInputStream((later+"372701").getBytes()));
        String error = "UKMOD file reform.txt, line 3: Person order differs from the first scheduled file. "
                + "Check that all UKMOD files use the same people in the same order.";
        assertEquals(error,assertThrows(StartupErrors.Input.class, () -> startup.reviewRequest(request)).getMessage());
        if (Files.getFileStore(root).getUsableSpace() > (2L<<30) + (64L<<20)) {
            assertEquals(error,assertThrows(StartupErrors.Input.class, () -> startup.prepareRequest(request,s -> fail(s))).getMessage());
            try (var files = Files.list(stage)) {
                assertFalse(files.anyMatch(p -> p.getFileName().toString().startsWith("prepare-")));
            }
        }
        assertEquals("saved",Files.readString(active));
        assertEquals("original",Files.readString(schedule));
        startup.upload(upload,new ByteArrayInputStream((names+"\n"+values+"\n"+values+"\n").getBytes()));
        startup.reviewRequest(request);
    }

    @Test void policyOrderHandlesPhysicalLinesMissingIdsAndDifferentCounts() throws Exception {
        var rows = List.of(List.of("a.txt","2015"),List.of("b.txt","2016"),List.of("c.txt","2017"));
        Path dir = Files.createDirectories(root.resolve("UKMOD/UKMODoutput"));
        Files.writeString(dir.resolve("a.txt"),"idperson\tvalue\r1\t0\r2\t0\r");
        Files.writeString(dir.resolve("b.txt"),"value\n0\n0\n");
        Path last = dir.resolve("c.txt");
        Files.writeString(last,"value\tIDPERSON\n"+"0".repeat(32750)+"\t1\r\n0\t2");
        SimPathsPolicyOrder.check(rows,root::resolve);
        for (var entry : Map.of("idperson\tidperson\n1\t1\n2\t2",1,
                "idperson\n2\n1",2,"idperson\n1\n",3,"value\n0\n0\n0",4,
                "value\tidperson\n0\t1\n0",3,"idperson\n1\nsecret",3,"idperson\n1\n\n",3).entrySet()) {
            Files.writeString(last,entry.getKey());
            var ex = assertThrows(StartupErrors.Input.class, () -> SimPathsPolicyOrder.check(rows,root::resolve));
            assertTrue(ex.getMessage().startsWith("UKMOD file c.txt, line "+entry.getValue()+":"),ex.getMessage());
            assertFalse(ex.getMessage().contains("secret"));
            assertNull(ex.getCause());
        }
    }

    @Test void mixedPoliciesRequireAnExplicitSourceForEachActiveFilenameAndNeverFallBack() throws Exception {
        Path input = examples(2019), stage = root.resolve("stage");
        var startup = new SimPathsUserDataStartup(input, stage);
        startup.initialiseExamples();
        var training = input.resolve("UKMOD/UKMODoutput/training/policy.txt");
        Files.writeString(training,"idperson\t"+Files.readString(training));
        for (var name : List.of("policy.txt", "reform.txt")) {
            startup.upload("EUROMODoutput/"+name, new ByteArrayInputStream(Files.readAllBytes(training)));
        }
        var request = new HashMap<>(startup.defaultsRequest());
        request.put("ukmodSource", "mixed");
        var first = List.of("policy.txt","2015","2015","Original");
        var reform = List.of("reform.txt","2028","2026","Reform");
        request.put("schedule", List.of(first, reform, List.of("ignored.txt","","","")));
        assertFalse(startup.defaultsRequested(request));
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request));
        for (var bad : List.of(Map.of("policy.txt","examples"),
                Map.of("policy.txt","unknown","reform.txt","uploads"),
                Map.of("policy.txt","examples","reform.txt","examples"),
                Map.of("policy.txt","examples","reform.txt","uploads","other.txt","uploads"))) {
            request.put("policySources", bad);
            assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request));
        }
        var sources = Map.of("policy.txt","examples","reform.txt","uploads");
        request.put("policySources", sources);
        var reviewed = startup.reviewRequest(request);
        assertEquals(List.of(first,reform), reviewed.get("schedule"));
        assertEquals(sources, reviewed.get("policySources"));
        var files = startup.selectedFiles(request);
        assertEquals(training, files.get("UKMOD/UKMODoutput/policy.txt"));
        assertEquals(stage.resolve("uploads/EUROMODoutput/reform.txt"), files.get("UKMOD/UKMODoutput/reform.txt"));
        request.put("policySources", Map.of("policy.txt","uploads","reform.txt","uploads"));
        assertEquals(stage.resolve("uploads/EUROMODoutput/policy.txt"), startup.selectedFiles(request).get("UKMOD/UKMODoutput/policy.txt"));
        request.put("ukmodSource","uploads");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request));
        request.put("ukmodSource","mixed");
        Files.delete(stage.resolve("uploads/EUROMODoutput/policy.txt"));
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request));
    }

    @Test void bundledSurveyWithUploadedPoliciesRequiresTheSelectedFilesAndMatchingYear() throws Exception {
        Path input = examples(2019);
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        startup.initialiseExamples();
        var selection = new HashMap<>(startup.defaultsRequest());
        selection.put("ukmodSource","uploads");
        assertFalse(startup.defaultsRequested(selection));
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
        String donor = "UKMOD/UKMODoutput/policy.txt";
        startup.upload("EUROMODoutput/policy.txt",new ByteArrayInputStream((String.join("\t",simpaths.data.Parameters.DONOR_POLICY_VARIABLES)+"\n").getBytes()));
        var files = startup.selectedFiles(selection);
        assertEquals(root.resolve("stage/uploads/EUROMODoutput/policy.txt"), files.get(donor));
        assertEquals(input.resolve("InitialPopulations/training/training_population_initial_UK_2019.csv"),
                files.get(SimPathsPreparedPopulation.survey(2019)));
        selection.put("year","2020");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
    }

    @Test void everySourcePairUsesOnlyItsSelectedFilesEvenWhenNamesCoincide() throws Exception {
        Path input = examples(2019), work = root.resolve("stage");
        var startup = new SimPathsUserDataStartup(input,work);
        startup.initialiseExamples();
        String donor = "UKMOD/UKMODoutput/policy.txt";
        String csv = SimPathsPreparedPopulation.survey(2019);
        var survey = input.resolve("InitialPopulations/training/training_population_initial_UK_2019.csv");
        var policy = input.resolve("UKMOD/UKMODoutput/training/policy.txt");
        startup.upload(csv,new ByteArrayInputStream(Files.readAllBytes(survey)));
        startup.upload("EUROMODoutput/policy.txt",new ByteArrayInputStream(Files.readAllBytes(policy)));
        var selection = new HashMap<>(startup.defaultsRequest());
        for (String population : List.of("uploads","examples")) {
            for (String ukmod : List.of("uploads","examples")) {
                selection.put("populationSource",population);
                selection.put("ukmodSource",ukmod);
                var files = startup.selectedFiles(selection);
                assertEquals(population.equals("examples") ? survey : work.resolve("uploads").resolve(csv), files.get(csv));
                assertEquals(ukmod.equals("examples") ? policy : work.resolve("uploads/EUROMODoutput/policy.txt"), files.get(donor));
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
                input.resolve("InitialPopulations/training/training_population_initial_UK_2021.csv"))));
        assertEquals(2019,startup.reviewRequest(selection).get("year"));
        assertEquals(input.resolve("UKMOD/UKMODoutput/training/policy.txt"),startup.selectedFiles(selection).get("UKMOD/UKMODoutput/policy.txt"));
        Files.delete(input.resolve("UKMOD/UKMODoutput/training/policy.txt"));
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
    }

    @Test void scheduleExplainsDifferentYearsAndOnlyOmitsBlankStartYears() throws Exception {
        var startup = new SimPathsUserDataStartup(examples(2019),root.resolve("stage"));
        var table = (Map<?,?>)startup.describe().get("table");
        var columns = (List<?>)table.get("columns");
        assertTrue(((Map<?,?>)columns.get(1)).get("help").toString().contains("Leave blank"));
        assertTrue(((Map<?,?>)columns.get(2)).get("help").toString().contains("inflation"));
        var delayed = List.of("uk_2026_std.txt","2028","2026","Delayed introduction");
        var base = List.of("uk_2015_std.txt","2020","2015","Base");
        assertEquals(List.of(base, delayed),startup.schedule(Map.of("schedule",List.of(
                List.of("uk_2015_std.txt","","2015","Omitted"),base,delayed))));
    }

    @Test void rejectsAmbiguityAtReviewAndBeforePreparationWithoutChangingInputs() throws Exception {
        var input = examples(2019);
        var startup = new SimPathsUserDataStartup(input,root.resolve("stage"));
        startup.initialiseExamples();
        var request = new HashMap<>(startup.defaultsRequest());
        var base = List.of("policy.txt","2020","2015","");
        var reform = List.of("reform.txt","2022","2021","");
        var blank = List.of("policy.txt","","2015","");
        for (var problem : Map.of(
                "filename", List.of("policy.txt","2023","2015","Reversion"),
                "policy start year", List.of("other.txt","2020","2023",""),
                "UKMOD system year", List.of("other.txt","2023","2015","")).entrySet()) {
            request.put("schedule", List.of(blank,base,reform,problem.getValue()));
            String expected = "rows 2 and 4 use the same " + problem.getKey();
            var error = assertThrows(StartupErrors.Input.class, () -> startup.reviewRequest(request));
            assertTrue(error.getMessage().contains(expected),error.getMessage());
            assertEquals(error.getMessage(),assertThrows(IllegalArgumentException.class,
                    () -> startup.prepareRequest(request, message -> fail(message))).getMessage());
        }
        request.put("schedule",List.of(blank,List.of("policy.txt","2015","2021","")));
        assertTrue(assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request))
                .getMessage().contains("system year 2015"));
        assertFalse(Files.exists(input.resolve("input.mv.db")));
    }

    @Test void preventsOnlyFilenamesThatTheCurrentReaderWouldTruncate() throws Exception {
        var startup = new SimPathsUserDataStartup(examples(2019),root.resolve("stage"));
        for (String name : List.of("baseline_txt_reform.txt","atxt.txt","txttxt.txt")) {
            var request = Map.<String,Object>of("schedule",List.of(List.of(name,"2020","2015","")));
            assertTrue(assertThrows(IllegalArgumentException.class, () -> startup.schedule(request))
                    .getMessage().contains("row 1"));
        }
        for (String name : List.of("txt.txt","txtfile.txt","baseline_TXT_reform.txt","normal.txt")) {
            var rows = List.of(List.of(name,"2020","2015",""));
            assertEquals(rows,startup.schedule(Map.of("schedule",rows)));
        }
    }

    @Test void workerComparesNativeNamesAndBothYearsBeforeInstallingInputs() throws Exception {
        var book = root.resolve("schedule.xlsx");
        var base = List.of("base.txt","2020","2015","");
        var reform = List.of("baseline_reform.txt","2022","2021","Reform");
        var expected = SimPathsUserDataPreparation.policyKeys(List.of(base,reform));
        var previous = simpaths.data.Parameters.UKMODpolicyScheduleSystemYearMap;
        SimPathsUserDataStartup.writeSchedule(book,List.of(reform,base));
        SimPathsUserDataPreparation.verifyPolicySchedule(book,expected);
        for (var changed : List.of(
                List.of("other.txt","2022","2021",""),
                List.of("baseline_reform.txt","2023","2021",""),
                List.of("baseline_reform.txt","2022","2022",""))) {
            SimPathsUserDataStartup.writeSchedule(book,List.of(base,changed));
            assertThrows(IOException.class, () -> SimPathsUserDataPreparation.verifyPolicySchedule(book,expected));
        }
        // Even if review were bypassed, the unmodified reader collapses this name to baseline.
        var ambiguous = List.of(base,List.of("baseline_txt_reform.txt","2022","2021",""));
        SimPathsUserDataStartup.writeSchedule(book,ambiguous);
        assertThrows(IOException.class, () -> SimPathsUserDataPreparation.verifyPolicySchedule(
                book, SimPathsUserDataPreparation.policyKeys(ambiguous)));
        var repeated = List.of(base,List.of("other.txt","2022","2015",""));
        SimPathsUserDataStartup.writeSchedule(book,repeated);
        assertThrows(IOException.class, () -> SimPathsUserDataPreparation.verifyPolicySchedule(
                book, SimPathsUserDataPreparation.policyKeys(repeated)));
        assertSame(previous,simpaths.data.Parameters.UKMODpolicyScheduleSystemYearMap);
    }

    @Test void restoresOnlySuppliedModelWorkbooksAndKeepsGuideSeparate() throws Exception {
        Path input = examples(2019);
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        Path guide = Files.writeString(input.resolve("FILE_DESCRIPTIONS.md"), "- Model assumptions");
        var book = input.resolve("regression_files/reg_wages.xlsx");
        Files.copy(input.resolve("UKMOD/UKMODoutput/training/DatabaseCountryYear.xlsx"), book);
        for (var name : SimPathsUserDataStartup.PREPARATION_WORKBOOKS) Files.copy(book, input.resolve(name));
        startup.initialiseExamples();
        assertEquals("- Model assumptions", startup.describe().get("inputGuide"));
        assertNotNull(SimPathsUserDataStartup.readOnlyReason(guide.getFileName().toString(),new InputEditingPolicy.State(false,false)));
        var session = new microsim.web.server.WebStartupSession(startup);
        for (var name : List.of("../reg_wages.xlsx", "sub/reg_wages.xlsx", "system_bu_names.xlsx",
                "economic_time_series.xlsx", "UKMOD/UKMODpolicySchedule.xlsx", "unknown.xlsx", "FILE_DESCRIPTIONS.md"))
            assertNull(session.originalWorkbook(name));
        var original = session.originalWorkbook("regression_files/reg_wages.xlsx");
        byte[] expected = Files.readAllBytes(book);
        Files.writeString(book,"replaced");
        assertNotEquals(-1L, Files.mismatch(original,book));
        session.buildStarting();
        try (var stream = Files.newInputStream(session.originalWorkbook("regression_files/reg_wages.xlsx"))) {
            microsim.web.server.InputFileUtils.replaceInputFile(book.toFile(),stream);
        }
        assertArrayEquals(expected,Files.readAllBytes(book));
        assertEquals(-1L, Files.mismatch(original,book));
    }

    @Test void startupOnlyOffersPreparationWorkbooksAndModelWorkbooksRemainEditable() throws Exception {
        Path input = examples(2019);
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        var books = List.of("economic_time_series.xlsx");
        for (String name : books) Files.writeString(input.resolve("model_parameters").resolve(name),"original");
        startup.initialiseExamples();
        var uploads = (List<?>) startup.describe().get("uploads");
        var spec = (Map<?,?>) uploads.stream().filter(o -> "workbooks".equals(((Map<?,?>) o).get("id")))
                .findFirst().orElseThrow();
        assertEquals(".xlsx", spec.get("accept"));
        assertEquals(books, spec.get("filenames"));
        var example = root.resolve("workbook.xlsx");
        for (String name : books) {
            Files.write(example, SimPathsEconomicWorkbookTest.workbook(book -> {}));
            assertTrue(spec.get("label").toString().contains(name));
            try (var stream = Files.newInputStream(example)) { startup.upload(name,stream); }
            assertEquals(-1L, Files.mismatch(example,startup.selectedFiles(startup.defaultsRequest()).get("model_parameters/"+name)));
        }
        for (String name : List.of("regression_files/reg_wages.xlsx","alignment_files/alignment_targets_employment.xlsx")) {
            Files.copy(example,input.resolve(name));
            assertFalse(spec.get("label").toString().contains(name));
            try (var stream = Files.newInputStream(example)) {
                var error = assertThrows(StartupErrors.Input.class, () -> startup.upload(name,stream));
                assertTrue(error.getMessage().contains("Input Files"));
            }
            assertNull(SimPathsUserDataStartup.readOnlyReason(name,new InputEditingPolicy.State(false,false)));
        }
        assertEquals(books.stream().sorted().toList(),startup.describe().get("candidateFiles"));
    }

    @Test void wrongUploadTypesAndDisguisedFilesCannotReplacePendingInputs() throws Exception {
        var input = examples(2019);
        var work = root.resolve("stage");
        var startup = new SimPathsUserDataStartup(input, work);
        for (var pair : Map.of("InitialPopulations/uk_2019.txt", "Starting population",
                "EUROMODoutput/population_initial_UK_2019.csv", "UKMOD", "uk_2019.txt", "Startup workbooks").entrySet()) {
            var error = assertThrows(StartupErrors.Input.class, () -> startup.upload(pair.getKey(),InputStream.nullInputStream()));
            assertTrue(error.getMessage().startsWith(pair.getValue()));
        }
        String population = SimPathsPreparedPopulation.survey(2019);
        String policy = "EUROMODoutput/uk_2019.txt";
        String workbook = "economic_time_series.xlsx";
        var csv = Files.readAllBytes(input.resolve("InitialPopulations/training/training_population_initial_UK_2019.csv"));
        var txt = String.join("\t", simpaths.data.Parameters.DONOR_POLICY_VARIABLES).getBytes();
        var original = input.resolve("model_parameters").resolve(workbook);
        Files.write(original, SimPathsEconomicWorkbookTest.workbook(book -> {}));
        var excel = Files.readAllBytes(original);
        var valid = Map.of(population, csv, policy, txt, workbook, excel);
        var wrong = Map.of(population, txt, policy, csv, workbook,
                Files.readAllBytes(input.resolve("UKMOD/UKMODoutput/training/DatabaseCountryYear.xlsx")));
        for (String path : valid.keySet()) {
            startup.upload(path, new ByteArrayInputStream(valid.get(path)));
            var error = assertThrows(StartupErrors.Input.class,
                    () -> startup.upload(path, new ByteArrayInputStream(wrong.get(path))));
            assertTrue(error.getMessage().contains(Map.of(population,"CSV",policy,"UKMOD",workbook,"inflation").get(path)));
            assertArrayEquals(valid.get(path), Files.readAllBytes(work.resolve("uploads").resolve(path)));
        }
        assertEquals(valid.keySet().stream().sorted().toList(),startup.describe().get("candidateFiles"));
    }

    @Test void rechecksTheSelectedWorkbookBeforeReviewAndPreparation() throws Exception {
        var input = examples(2021);
        var active = input.resolve(SimPathsUserDataStartup.ECONOMIC);
        var work = root.resolve("stage");
        var original = SimPathsEconomicWorkbookTest.workbook(book -> {});
        Files.write(active, original);
        var startup = new SimPathsUserDataStartup(input,work);
        startup.initialiseExamples();
        var request = startup.defaultsRequest();
        startup.upload("economic_time_series.xlsx", new ByteArrayInputStream(original));
        startup.reviewRequest(request);
        Files.write(work.resolve("uploads/economic_time_series.xlsx"),
                SimPathsEconomicWorkbookTest.workbook(book -> book.getSheet("gdp").createRow(7)));
        var messages = new ArrayList<String>();
        var review = assertThrows(StartupErrors.FileProblem.class, () -> startup.reviewRequest(request));
        var prepare = assertThrows(StartupErrors.FileProblem.class, () -> startup.prepareRequest(request,messages::add));
        assertTrue(review.getMessage().contains("gdp, row 8"));
        assertEquals(review.getMessage(),prepare.getMessage());
        assertTrue(messages.isEmpty());
        assertArrayEquals(original,Files.readAllBytes(active));
        startup.discardUploads();
        startup.reviewRequest(request);
    }

    @Test void missingPopulationDoesNotOfferDefaultsOrSilentlyChooseAnotherYear() throws Exception {
        Path input = examples(2021);
        Path population = input.resolve("InitialPopulations/training/training_population_initial_UK_2021.csv");
        Files.move(population, population.resolveSibling("population_initial_UK_2019.csv"));
        var startup = new SimPathsUserDataStartup(input, root.resolve("stage"));
        startup.initialiseExamples();
        assertFalse(startup.describe().containsKey("defaults"));
        var request = new HashMap<>(request());
        request.put("populationSource","examples");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(request));
    }
    @Test void defaultsUseSurveyYearAndOriginalWorkbooksWithoutChangingActiveInputsOnReview() throws Exception {
        Path input = examples(2021);
        Path workbook = input.resolve("regression_files/reg_wages.xlsx");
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
        assertTrue(((Map<?,?>)review.get("files")).get("regression_files/reg_wages.xlsx").toString().startsWith("8:"));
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
        Files.writeString(input.resolve("model_parameters/economic_time_series.xlsx"),"changed");
        assertTrue(startup.workbooksModified());
        selection.put("useSuppliedWorkbooks","true");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
        selection.put("year","2019");selection.remove("useSuppliedWorkbooks");
        assertThrows(IllegalArgumentException.class, () -> startup.reviewRequest(selection));
    }
    @Test void protectedInflationCannotBeOverriddenAtBuild() {
        var current = SimPathsStartupConfig.userData(2021, List.of(List.of("a.txt","2015","2026","")));
        double index = new simpaths.model.SimPathsModel(simpaths.model.enums.Country.UK,2021).getInflation();
        var rule = current.constraints().get("inflation");
        assertEquals(rule.minimum(),rule.maximum());
        current.validateBuildParameters(Map.of("inflation",index,"wageGrowth",123.0));
        current.validateBuildParameters(Map.of());
        assertThrows(IllegalArgumentException.class, () -> current.validateBuildParameters(Map.of("inflation",index+1)));
        var later = SimPathsStartupConfig.userData(2021, List.of(List.of("b.txt","2025","2015","")));
        assertFalse(later.constraints().containsKey("inflation"));
        later.validateBuildParameters(Map.of("inflation",index+1));
    }
    @Test void webFieldsFollowReleaseAndExcludeUnsupportedOptimisation() {
        var model = new simpaths.model.SimPathsModel(simpaths.model.enums.Country.UK,2021);
        var fields = new ArrayList<Map<String,Object>>();
        microsim.web.server.ParameterIntrospection.extractParameters(model,fields);
        var names = fields.stream().map(f -> f.get("name")).toList();
        assertTrue(names.containsAll(List.of("startYear","inflation","wageGrowth","savingReturns","debtCostLow","debtCostHigh")));
        assertFalse(model.isEnableIntertemporalOptimisations());
        String option = "enableIntertemporalOptimisations";
        assertFalse(names.contains(option));
        assertTrue(microsim.web.server.ParameterIntrospection.validateBuildTypes(
                Map.of(option,true), model.getClass()).containsKey(option));
        assertFalse(SimPathsUserDataStartup.parameterPath("scenario/scenario_CPI.xlsx"));
        assertNotNull(SimPathsUserDataStartup.readOnlyReason(SimPathsUserDataStartup.ECONOMIC,
                new InputEditingPolicy.State(false,true)));
    }
    @Test void userProfileFollowsModelDefaults() {
        var model = new simpaths.model.SimPathsModel(simpaths.model.enums.Country.UK, 2021);
        var profile = SimPathsStartupConfig.userData(2021);
        assertEquals(model.getPopSize(),profile.populationSize());
        assertEquals(model.getEndYear(),profile.endYear());
        assertEquals(model.getRandomSeedIfFixed(),profile.seed());
        assertEquals(2021,profile.startYear());
        assertTrue(profile.includeObserver());
    }
    @Test void userProfileDoesNotInheritTrainingEndYearCeiling() {
        var user = SimPathsStartupConfig.userData(2019);
        assertDoesNotThrow(() -> user.validateBuildParameters(Map.of("endYear",2040)));
        assertThrows(IllegalArgumentException.class, () -> user.validateBuildParameters(Map.of("endYear",2018)));
        assertNotNull(SimPathsUserDataStartup.readOnlyReason("UKMOD/UKMODpolicySchedule.xlsx",new InputEditingPolicy.State(false,true)));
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
        // The worker refuses to start below its 2 GiB reserve. This tiny invalid
        // workbook fails preflight before any database or CSV import.
        org.junit.jupiter.api.Assumptions.assumeTrue(Files.getFileStore(root).getUsableSpace() > (2L<<30) + (64L<<20));
        Path input = root.resolve("input"), stage = root.resolve("stage"); Files.createDirectories(input);
        Path bad = root.resolve("economic_time_series.xlsx"); Files.writeString(bad,"not a workbook");
        Files.writeString(input.resolve("input.mv.db"),"existing database");
        Files.createDirectories(input.resolve("UKMOD"));
        Files.writeString(input.resolve("UKMOD/UKMODpolicySchedule.xlsx"),"existing schedule");
        var messages = new java.util.concurrent.CopyOnWriteArrayList<String>();
        assertThrows(IOException.class, () -> SimPathsUserDataPreparation.run(input,stage,Map.of(SimPathsUserDataStartup.ECONOMIC,bad),
                List.of(List.of("policy_2019.txt","2019","2019","Example")),2019,messages::add));
        assertTrue(messages.stream().anyMatch(m -> m.contains("Preparation failed while checking files")), messages.toString());
        assertEquals("existing database",Files.readString(input.resolve("input.mv.db")));
        assertEquals("existing schedule",Files.readString(input.resolve("UKMOD/UKMODpolicySchedule.xlsx")));
        try (var files = Files.list(stage)) { assertEquals(0,files.count()); }
    }
}
