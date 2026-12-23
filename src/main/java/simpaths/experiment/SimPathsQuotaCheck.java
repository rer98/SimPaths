/* (C) Copyright 2026, by Ross Richardson
 * Check the packaged storage implementation before building the UK user-data image.
 * @author ross richardson
 */
package simpaths.experiment;

import microsim.web.server.SessionStorage;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

public final class SimPathsQuotaCheck {
    private SimPathsQuotaCheck() {}

    public static void main(String[] args) throws IOException {
        long total = Files.getFileStore(Path.of(".")).getTotalSpace();
        long allowance = Long.parseLong(System.getenv("JASMINE_STORAGE_BYTES"));
        var storage = SessionStorage.fromEnvironment();
        if (args.length == 1 && args[0].equals("match") && total == allowance && total > 0) {
            var status = storage.status();
            if ("docker-quota".equals(status.get("accounting"))
                    && Boolean.TRUE.equals(status.get("quotaCapacityVerified"))
                    && Long.valueOf(total).equals(status.get("allowanceBytes"))) {
                return;
            }
            throw new IllegalStateException("The packaged server does not report verified Docker quota capacity");
        }
        if (args.length == 1 && args[0].equals("mismatch") && total != allowance && allowance > 0) {
            try {
                storage.requireBuildCapacity();
            } catch (IOException expected) {
                // The same filesystem was readable in the positive check.
                return;
            }
            throw new IllegalStateException("The packaged server accepted a mismatched quota");
        }
        throw new IllegalArgumentException("Unexpected quota test case or filesystem size");
    }
}
