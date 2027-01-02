/* (C) Copyright 2026, by Ross Richardson
 * Verify the UK inflation observations used to prepare donor matching keys.
 * @author ross richardson
 */
package simpaths.experiment;

import microsim.web.server.StartupErrors;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import org.apache.poi.ss.usermodel.*;
import simpaths.data.Parameters;
import simpaths.model.taxes.KeyFunction4;

final class SimPathsDonorInflation {
    private SimPathsDonorInflation() {}

    static int through(List<List<String>> schedule) {
        int last = Math.max(Parameters.BASE_PRICE_YEAR, KeyFunction4.INCOME_REF_YEAR);
        for (var row : schedule) last = Math.max(last, Integer.parseInt(row.get(2)));
        return last;
    }

    // Compare raw observations exactly. Even a small change can cross a matching
    // threshold. Keep the original file hash separately for provenance and samples.
    static Map<Integer, Double> read(Path file, List<List<String>> schedule) throws IOException {
        // Both the isolated worker and the reuse checks read the actual staged copy here.
        SimPathsEconomicWorkbook.validate(file);
        try (var stream = Files.newInputStream(file, LinkOption.NOFOLLOW_LINKS);
             var book = WorkbookFactory.create(stream)) {
            var sheet = book.getSheet("inflation");
            if (sheet == null || sheet.getRow(0) == null
                    || !"Year".equalsIgnoreCase(String.valueOf(sheet.getRow(0).getCell(0)).trim())
                    || !"Value".equalsIgnoreCase(String.valueOf(sheet.getRow(0).getCell(1)).trim()))
                throw new StartupErrors.FileProblem("Expected Year and Value in the inflation worksheet.");
            // Build searches the entire header by name, whereas the donor
            // loader reads the first two columns. Both must read the same data.
            var formatter = new DataFormatter();
            for (Cell cell : sheet.getRow(0)) {
                if (cell.getColumnIndex() < 2) continue;
                String label = formatter.formatCellValue(cell).trim();
                if ("Year".equalsIgnoreCase(label) || "Value".equalsIgnoreCase(label))
                    throw new StartupErrors.FileProblem("Duplicate Year or Value column in the inflation worksheet.");
            }
            var series = new TreeMap<Integer, Double>();
            for (Row row : sheet) {
                if (row.getRowNum() == 0) continue;
                Cell y = row.getCell(0, Row.MissingCellPolicy.RETURN_BLANK_AS_NULL);
                Cell v = row.getCell(1, Row.MissingCellPolicy.RETURN_BLANK_AS_NULL);
                if (y == null && v == null) continue;
                // ExcelAssistant reads numeric cells directly and ignores formulas.
                if (y == null || v == null || y.getCellType() != CellType.NUMERIC || v.getCellType() != CellType.NUMERIC)
                    throw new StartupErrors.FileProblem("Use numeric years and inflation indices without formulas.");
                double year = y.getNumericCellValue(), value = v.getNumericCellValue();
                if (year != (int) year || year < 1 || year > 9999 || !Double.isFinite(value) || value <= 0
                        || series.put((int) year, value) != null)
                    throw new StartupErrors.FileProblem("Use distinct integer years and positive finite inflation indices.");
            }
            if (!series.containsKey(Parameters.BASE_PRICE_YEAR) || !series.containsKey(KeyFunction4.INCOME_REF_YEAR))
                throw new StartupErrors.FileProblem("Missing base or matching reference year in inflation worksheet.");
            int last = through(schedule);
            // Keep the native extrapolation path for policies beyond the supplied
            // series. Never authorise selective reuse from incomplete coverage.
            for (var row : schedule)
                if (!series.containsKey(Integer.parseInt(row.get(2)))) return Map.of();
            var relevant = series.headMap(last, true);
            if (relevant.size() != last - relevant.firstKey() + 1) return Map.of();
            return Map.copyOf(relevant);
        } catch (RuntimeException invalid) {
            throw new StartupErrors.FileProblem("Cannot read the inflation worksheet in economic_time_series.xlsx.", invalid);
        }
    }

    static boolean matches(Map<Integer, Double> recorded, Path file, List<List<String>> schedule) throws IOException {
        return recorded != null && !recorded.isEmpty() && recorded.equals(read(file, schedule));
    }
}
