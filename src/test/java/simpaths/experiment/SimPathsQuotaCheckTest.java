/* (C) Copyright 2026, by Ross Richardson
 * Run the image quota checks against the actual server with isolated process settings.
 * @author ross richardson
 */
package simpaths.experiment;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

class SimPathsQuotaCheckTest {
    @TempDir Path root;

    private void check(String mode, String scenario, long bytes, String failure) throws Exception {
        var command = new ProcessBuilder(Path.of(System.getProperty("java.home"), "bin", "java").toString(),
                "-Xmx64m", "-cp", System.getProperty("java.class.path"), SimPathsQuotaCheck.class.getName(), scenario)
                .directory(root.toFile()).redirectErrorStream(true);
        var env = command.environment();
        env.put("JASMINE_STORAGE_ACCOUNTING", mode);
        env.put("JASMINE_STORAGE_BYTES", Long.toString(bytes));
        env.remove("JASMINE_STORAGE_WARN_BYTES");
        env.remove("JASMINE_STORAGE_RESERVE_BYTES");
        var process = command.start();
        try {
            assertTrue(process.waitFor(20, TimeUnit.SECONDS));
            String output = new String(process.getInputStream().readAllBytes());
            if (failure == null) {
                assertEquals(0, process.exitValue(), output);
            } else {
                assertNotEquals(0, process.exitValue(), output);
                assertTrue(output.contains(failure), output);
            }
        } finally {
            process.destroyForcibly();
        }
    }

    @Test void verifiesQuotaReportingAndRejectionOfWrongCapacity() throws Exception {
        long capacity = Files.getFileStore(root).getTotalSpace();
        check("docker-quota", "match", capacity, null);
        check("docker-quota", "mismatch", capacity + 1, null);
        check("docker-quota", "mismatch", capacity, "Unexpected quota test case");
    }

    @Test void fileAccountingCannotPassEitherCheck() throws Exception {
        long capacity = Files.getFileStore(root).getTotalSpace();
        check("files", "match", capacity, "does not report verified Docker quota");
        check("files", "mismatch", capacity + 1, "accepted a mismatched quota");
    }
}
