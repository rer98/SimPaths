/* (C) Copyright 2027, by Ross Richardson
 * UK online checks for the workbook shared by the starting-value and annual series readers.
 * @author ross richardson
 */
package simpaths.experiment;

import microsim.web.server.StartupErrors;
import java.io.IOException;
import java.nio.file.Path;
import java.util.*;
import microsim.web.server.WorkbookBudget;
import org.apache.poi.openxml4j.opc.OPCPackage;
import org.apache.poi.openxml4j.opc.PackageAccess;
import org.apache.poi.ss.util.CellReference;
import org.apache.poi.util.XMLHelper;
import org.apache.poi.xssf.eventusermodel.XSSFReader;
import org.apache.poi.xssf.model.SharedStrings;
import org.xml.sax.Attributes;
import org.xml.sax.InputSource;
import org.xml.sax.helpers.DefaultHandler;

final class SimPathsEconomicWorkbook {
    // Parameters.readEconomicTimeSeriesStartValues and loadTimeSeriesFactorMaps in UK 2026.12.24.
    private static final List<String> SHEETS = List.of("inflation", "gdp", "wage_growth", "saving_returns",
            "debt_cost_low", "debt_cost_hi", "carer_hourly_wage", "pension_returns", "housing_returns", "mortgage_rates");
    private static final Set<String> REBASED = Set.of("inflation", "gdp", "wage_growth");
    private SimPathsEconomicWorkbook() {}

    // Only fixed sheet names, generated coordinates and instructions may reach a user.
    static final class Invalid extends StartupErrors.Input {
        private Invalid(String detail) { super(detail); }
    }

    static void validate(Path path) throws IOException {
        WorkbookBudget.validate(path, SimPathsUserDataStartup.ECONOMIC);
        try { validateAfterBudget(path); }
        catch (Invalid problem) {
            throw new StartupErrors.FileProblem("economic_time_series.xlsx — " + problem.getMessage(), problem);
        }
    }

    // StartupUploads already enforces WorkbookBudget and the browser prefixes the filename.
    // Stream the ten worksheets. Never evaluate a formula or trust its cached result.
    static void validateAfterBudget(Path path) {
        try (var pkg = OPCPackage.open(path.toFile(), PackageAccess.READ)) {
            var reader = new XSSFReader(pkg);
            reader.setUseReadOnlySharedStringsTable(true);
            var strings = reader.getSharedStringsTable();
            var sheets = (XSSFReader.SheetIterator) reader.getSheetsData();
            var missing = new LinkedHashSet<>(SHEETS);
            while (sheets.hasNext()) {
                try (var input = sheets.next()) {
                    String name = sheets.getSheetName().toLowerCase(Locale.ROOT);
                    if (!SHEETS.contains(name)) continue;
                    if (!missing.remove(name)) throw new Invalid("Repeated worksheet " + name + ".");
                    var rows = new Observations(name, strings);
                    var xml = XMLHelper.newXMLReader();
                    xml.setContentHandler(rows);
                    xml.parse(new InputSource(input));
                    if (!rows.hasHeader) throw new Invalid(name + " needs a heading row in row 1.");
                    if (!rows.hasValues) throw new Invalid(name + " needs observations in columns A and B.");
                }
            }
            if (!missing.isEmpty()) throw new Invalid("Missing worksheet " + missing.getFirst() + ".");
        } catch (Invalid problem) {
            throw problem;
        } catch (Exception unreadable) {
            throw new Invalid("Choose a readable Excel workbook.");
        }
    }

    private static final class Observations extends DefaultHandler {
        private final String sheet;
        private final SharedStrings strings;
        private final StringBuilder text = new StringBuilder();
        private int row, column;
        private boolean data, reading, year, value, hasHeader, hasValues;
        private String type;

        Observations(String sheet, SharedStrings strings) {
            this.sheet = sheet;
            this.strings = strings;
        }

        private Invalid problem(int col, String instruction) {
            return new Invalid(sheet + "!" + CellReference.convertNumToColString(col) + row + ". " + instruction);
        }

        @Override public void startElement(String uri, String local, String qName, Attributes attrs) {
            if ("sheetData".equals(local)) data = true;
            if (!data) return;
            switch (local) {
                case "row" -> {
                    String number = attrs.getValue("r");
                    row = number == null ? row + 1 : Integer.parseInt(number);
                    column = -1;
                    year = value = false;
                }
                case "c" -> {
                    String address = attrs.getValue("r");
                    column = address == null ? column + 1 : new CellReference(address).getCol();
                    type = attrs.getValue("t");
                    text.setLength(0);
                }
                case "f" -> {
                    if (row > 1 && column < 2)
                        throw problem(column, "Replace the formula with its numeric result using Paste Values.");
                }
                case "v", "t" -> reading = row == 1 || column < 2;
            }
        }

        @Override public void characters(char[] chars, int start, int length) {
            if (reading) text.append(chars, start, length);
        }

        @Override public void endElement(String uri, String local, String qName) {
            if (!data) return;
            switch (local) {
                case "v", "t" -> reading = false;
                case "c" -> {
                    if (row == 1) heading();
                    else if (column < 2) number();
                }
                case "row" -> finishRow();
                case "sheetData" -> data = false;
            }
        }

        private void heading() {
            String label = text.toString();
            if ("s".equals(type)) label = strings.getItemAt(Integer.parseInt(label)).getString();
            label = label.trim();
            // Defaults follow named headings, falling back to A/B (including mortgage_rates).
            // Annual data always come from A/B. Notes in later columns are fine.
            if ("Year".equalsIgnoreCase(label)) {
                if (column != 0) throw problem(column, "Use Year only in column A.");
                year = true;
            }
            if ("Value".equalsIgnoreCase(label)) {
                if (column != 1) throw problem(column, "Use Value only in column B.");
                value = true;
            }
        }

        private void number() {
            if (type != null && !"n".equals(type))
                throw problem(column, "Enter a numeric value. For a formula, use Paste Values.");
            if (text.isEmpty()) return;
            double n;
            try { n = Double.parseDouble(text.toString()); }
            catch (NumberFormatException e) { throw problem(column, "Enter a number."); }
            if (!Double.isFinite(n)) throw problem(column, "Enter a finite number.");
            if (column == 0) {
                if (n != (int) n) throw problem(0, "Enter a whole year.");
                year = true;
            } else value = true;
        }

        private void finishRow() {
            if (row == 1) {
                hasHeader = true;
                if ("inflation".equals(sheet) && (!year || !value))
                    throw problem(!year ? 0 : 1, "Use Year in A1 and Value in B1.");
            } else if (year && value) {
                hasValues = true;
            } else if (year || value) {
                throw problem(year ? 1 : 0, "Complete the year and value or delete the entire row.");
            } else if (REBASED.contains(sheet)) {
                // An absent row never reaches this method. The native index loader visits stored blanks.
                throw new Invalid(sheet + ", row " + row + ". Delete the empty Excel row. Clearing its cells leaves the row in place.");
            }
        }
    }
}
