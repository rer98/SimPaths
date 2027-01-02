/* (C) Copyright 2027, by Ross Richardson
 * UK workbook compatibility, candidate replacement and failure before reusing donors.
 * @author ross richardson
 */
package simpaths.experiment;

import microsim.web.server.StartupErrors;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.function.Consumer;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

class SimPathsEconomicWorkbookTest {
    @TempDir Path root;
    private static final String NAME = "economic_time_series.xlsx";
    private static final String CARER = "carer_hourly_wage";

    static void addOtherSeries(XSSFWorkbook book, double wage) {
        for (String name : List.of("gdp","wage_growth","saving_returns","pension_returns",
                "housing_returns","mortgage_rates","debt_cost_low","debt_cost_hi",CARER)) {
            var sheet = book.createSheet(name);
            var header = sheet.createRow(0);
            header.createCell(0).setCellValue(name.equals("mortgage_rates") ? "\\" : "Year");
            header.createCell(1).setCellValue("Value");
            var row = sheet.createRow(1);
            row.createCell(0).setCellValue(2021);
            row.createCell(1).setCellValue(name.equals("wage_growth") ? wage : 1);
        }
    }

    static byte[] workbook(Consumer<XSSFWorkbook> edit) throws IOException {
        try (var book = new XSSFWorkbook(); var out = new ByteArrayOutputStream()) {
            var sheet = book.createSheet("inflation");
            var header = sheet.createRow(0);
            header.createCell(0).setCellValue("Year");
            header.createCell(1).setCellValue("Value");
            for (int year=2015; year<=2022; year++) {
                var row = sheet.createRow(year-2014);
                row.createCell(0).setCellValue(year);
                row.createCell(1).setCellValue(100);
            }
            addOtherSeries(book, 1);
            edit.accept(book);
            book.write(out);
            return out.toByteArray();
        }
    }

    private SimPathsUserDataStartup startup() throws IOException {
        var original = root.resolve("input").resolve(SimPathsUserDataStartup.ECONOMIC);
        Files.createDirectories(original.getParent());
        Files.write(original, workbook(book -> {}));
        return new SimPathsUserDataStartup(root.resolve("input"),root.resolve("stage"));
    }

    private static String reject(SimPathsUserDataStartup startup, Consumer<XSSFWorkbook> edit, String location)
            throws Exception {
        byte[] bytes = workbook(edit);
        var ex = assertThrows(StartupErrors.Input.class, () -> startup.upload(NAME,new ByteArrayInputStream(bytes)));
        assertTrue(ex.getMessage().contains(location), ex::getMessage);
        assertFalse(ex.getMessage().contains("PRIVATE"));
        return ex.getMessage();
    }

    @Test void preservesPreviousCandidateAndActiveWorkbookOnInvalidReplacement() throws Exception {
        var provider = startup();
        var active = root.resolve("input").resolve(SimPathsUserDataStartup.ECONOMIC);
        var before = Files.readAllBytes(active);
        var accepted = workbook(book -> book.getSheet(CARER).getRow(1).getCell(1).setCellValue(11));
        provider.upload(NAME,new ByteArrayInputStream(accepted));
        assertTrue(reject(provider, book -> {
            var row = book.getSheet(CARER).createRow(13);
            row.createCell(0).setCellValue(2022);
            var cell = row.createCell(1);
            cell.setCellFormula("6+6");
            book.getCreationHelper().createFormulaEvaluator().evaluateFormulaCell(cell);
        },CARER+"!B14").contains("Paste Values"));
        reject(provider, book -> book.getSheet(CARER).getRow(1).getCell(1).setCellValue("12"),CARER+"!B2");
        reject(provider, book -> book.getSheet("gdp").getRow(1).getCell(0).setCellValue("PRIVATE"),"gdp!A2");
        assertArrayEquals(before, Files.readAllBytes(active));
        var uploads = root.resolve("stage/uploads");
        assertArrayEquals(accepted,Files.readAllBytes(uploads.resolve(NAME)));
        try (var files=Files.list(uploads)) { assertEquals(List.of(uploads.resolve(NAME)),files.toList()); }
    }

    @Test void rejectsShiftedOrRepeatedHeadingsButAllowsNotesAndYearGaps() throws Exception {
        var provider = startup();
        reject(provider, book -> {
            var header = book.getSheet(CARER).getRow(0);
            header.getCell(1).setCellValue("Baseline");
            header.createCell(2).setCellValue("Value");
        },CARER+"!C1");
        reject(provider, book -> book.getSheet("debt_cost_low").getRow(0).createCell(3).setCellValue(" YEAR "), "debt_cost_low!D1");
        reject(provider, book -> book.getSheet("saving_returns").getRow(0).createCell(2).setCellValue("vaLue"), "saving_returns!C1");
        var bytes = workbook(book -> {
            var gdp = book.getSheet("gdp");
            gdp.getRow(0).createCell(2).setCellValue("Notes");
            gdp.getRow(1).createCell(2).setCellValue("Comment");
            var later = gdp.createRow(3);
            later.createCell(0).setCellValue(2023);
            later.createCell(1).setCellValue(104.25);
            book.getSheet("mortgage_rates").createRow(3).createCell(0).setBlank();
            book.getSheet("debt_cost_hi").createRow(17);
        });
        provider.upload(NAME,new ByteArrayInputStream(bytes));
        assertArrayEquals(bytes,Files.readAllBytes(root.resolve("stage/uploads").resolve(NAME)));
    }

    @Test void identifiesTheWorksheetAndPhysicalExcelRow() throws Exception {
        var provider = startup();
        for (String name : List.of("inflation","gdp","wage_growth")) {
            var message = reject(provider, book -> {
                var row = book.getSheet(name).createRow(42);
                row.createCell(0).setBlank();
                row.createCell(1).setBlank();
            }, name+", row 43");
            assertTrue(message.contains("Delete"));
        }
        reject(provider, book -> book.removeSheetAt(book.getSheetIndex("wage_growth")), "wage_growth");
        reject(provider, book -> book.getSheet("gdp").getRow(1).getCell(1).setBlank(), "gdp!B2");
        reject(provider, book -> book.getSheet("gdp").getRow(1).getCell(0).setCellValue(2021.5), "gdp!A2");
        reject(provider, book -> book.getSheet("gdp").getRow(1).getCell(0).setCellFormula("2000+21"),"gdp!A2");
    }
}
