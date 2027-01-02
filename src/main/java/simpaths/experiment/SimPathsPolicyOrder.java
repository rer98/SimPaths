/* (C) Copyright 2027, by Ross Richardson
 * Verify positional UKMOD joins in the shared online preparation adapter.
 * @author ross richardson
 */
package simpaths.experiment;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;
import java.util.function.Function;
import microsim.web.server.StartupErrors;

final class SimPathsPolicyOrder {
    private long[] reference = new long[4096];
    private int count;

    static void check(List<List<String>> schedule, Function<String, Path> selected) {
        if (schedule.size() < 2) return;
        var files = schedule.stream().sorted(Comparator.comparingInt(row -> Integer.parseInt(row.get(1))))
                .map(row -> selected.apply("UKMOD/UKMODoutput/" + row.getFirst())).toList();
        var order = new SimPathsPolicyOrder();
        for (int i = 0; i < files.size(); i++) {
            Path file = files.get(i);
            try {
                order.read(file, i == 0);
            } catch (IOException e) {
                throw new StartupErrors.Input("Cannot check UKMOD person order in " + file.getFileName() + ".", e);
            }
        }
    }

    private static StartupErrors.Input problem(Path file, int line, String reason) {
        return new StartupErrors.Input("UKMOD file " + file.getFileName() + ", line " + line + ": " + reason);
    }

    // Match the importer's physical lines and literal tabs, including CRLF across buffer boundaries.
    // Bound the line before allocating a whole string. Only the first file's numeric IDs are retained.
    private void read(Path file, boolean first) throws IOException {
        try (var reader = Files.newBufferedReader(file)) {
            var buffer = new char[32768];
            var row = new StringBuilder();
            boolean cr = false;
            int line = 1, column = -1;
            for (int n; (n = reader.read(buffer)) != -1;) {
                int start = 0;
                for (int i = 0; i < n; i++) {
                    char c = buffer[i];
                    if (c == '\r' || c == '\n') {
                        if (!(cr && c == '\n')) {
                            row.append(buffer, start, i - start);
                            column = accept(file, first, line++, column, row);
                            row.setLength(0);
                        }
                        start = i + 1;
                    }
                    cr = c == '\r';
                }
                row.append(buffer, start, n - start);
                if (row.length() > 2 * 1024 * 1024) throw problem(file, line, "Row exceeds the input limit.");
            }
            if (!row.isEmpty()) accept(file, first, line++, column, row);
            if (line == 1) throw problem(file, 1, "Missing header.");
            if (!first && line - 2 != count) throw problem(file, line, "Fewer people than in the first scheduled file.");
        }
    }

    private int accept(Path file, boolean first, int line, int column, StringBuilder row) {
        if (line > 2_000_000 || row.length() > 2 * 1024 * 1024)
            throw problem(file, line, "UKMOD input limit exceeded.");
        if (line == 1) {
            var names = row.toString().split("\t", -1);
            for (int i = 0; i < names.length; i++) {
                if (!names[i].strip().equalsIgnoreCase("idperson")) continue;
                if (column >= 0) throw problem(file, line, "Duplicate idperson column.");
                column = i;
            }
            if (first && (column < 0 || !names[column].equals("idperson")))
                throw problem(file, line, "The first scheduled file must include idperson.");
            return column;
        }
        int index = line - 2;
        if (!first && index >= count) throw problem(file, line, "More people than in the first scheduled file.");
        if (column < 0) return column; // A later outputs-only file permits a count check only.
        int start = 0;
        for (int i = 0; i < column; i++) {
            start = row.indexOf("\t", start) + 1;
            if (start == 0) throw problem(file, line, "Missing idperson value.");
        }
        int end = row.indexOf("\t", start);
        long id;
        try {
            id = Long.parseLong(row.substring(start, end < 0 ? row.length() : end).strip());
        } catch (NumberFormatException ignored) {
            throw problem(file, line, "Missing or invalid idperson value.");
        }
        if (first) {
            if (count == reference.length) reference = Arrays.copyOf(reference, 2 * count);
            reference[count++] = id;
        } else if (id != reference[index]) {
            throw problem(file, line, "Person order differs from the first scheduled file. "
                    + "Check that all UKMOD files use the same people in the same order.");
        }
        return column;
    }
}
