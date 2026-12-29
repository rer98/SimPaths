/* (C) Copyright 2026, by Ross Richardson
 * Prepare completed SingleRun simulations in one session-local background worker.
 * @author ross richardson
 */
package simpaths.experiment;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.attribute.PosixFilePermissions;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.concurrent.FutureTask;
import java.util.concurrent.Semaphore;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import microsim.engine.SimulationEngine;
import microsim.web.SimulationServer;
import microsim.web.server.CompletedRun;
import microsim.web.server.SessionStorage;
import microsim.web.server.WebBuildQueue;

import static simpaths.experiment.SimPathsVisualiserInputs.Status.*;

final class SimPathsVisualiser implements AutoCloseable {
    enum Phase { QUEUED, PREPARING, UNAVAILABLE, LOW_STORAGE, BUSY, FAILED, READY }
    record Result(Phase phase, SimPathsVisualiserInputs.Status inputs) {}

    private static final long MIB = 1024L * 1024;
    private static final ObjectMapper JSON = new ObjectMapper();
    private static volatile SimPathsVisualiser session;
    private final Map<UUID, String> receipts = new ConcurrentHashMap<>();
    private final Semaphore reader = new Semaphore(1, true);
    private final Map<UUID, Result> results = new ConcurrentHashMap<>();
    private final ThreadPoolExecutor worker = new ThreadPoolExecutor(1, 1, 0, TimeUnit.SECONDS,
            new ArrayBlockingQueue<>(8), Thread.ofPlatform().daemon().name("singlerun-visualiser").factory(),
            new ThreadPoolExecutor.AbortPolicy());
    private volatile UUID latest;
    private volatile boolean shortRun;
    private final Path root;
    private final Calculator calculator;
    private final SessionStorage storage;

    @FunctionalInterface
    interface Calculator {
        void prepare(CompletedRun run, SimPathsVisualiserInputs inputs, Path work) throws Exception;
    }

    // Only web launchers opt in. Desktop simulations and MultiRun have no session worker.
    static void startServer() {
        String home = System.getenv("SIMPATHS_VISUALISER_HOME");
        if (home != null && !home.isBlank()) {
            Path runtime = Path.of(home);
            if (!runtime.isAbsolute()) throw new IllegalArgumentException("Expected absolute Visualiser runtime path");
            session = new SimPathsVisualiser(Path.of(".simpaths-visualiser"),
                    SessionStorage.fromEnvironment(), process(runtime));
            Runtime.getRuntime().addShutdownHook(new Thread(session::close, "singlerun-visualiser-close"));
            SimulationServer.setCompletedRunHandler(run -> {
                var manager = SimulationEngine.getInstance().getManager(SimPathsCollector.class.getCanonicalName());
                session.submit(run, manager instanceof SimPathsCollector collector ? collector : null);
            });
            if (Files.isRegularFile(runtime.resolve("read.py"), LinkOption.NOFOLLOW_LINKS))
                SimulationServer.setRunResults(session.new Charts(runtime));
            boolean overlap = "true".equalsIgnoreCase(System.getenv("SIMPATHS_VISUALISER_CONCURRENT_BUILD"))
                    && !SimPathsQuickStart.isEnabled() && Runtime.getRuntime().availableProcessors() >= 2
                    && java.lang.management.ManagementFactory.getOperatingSystemMXBean()
                        instanceof com.sun.management.OperatingSystemMXBean os
                    && os.getTotalMemorySize() >= 5 * 1024 * MIB;
            SimulationServer.setBuildQueue(new WebBuildQueue(() -> session.preparation(overlap)));
        }
        SimulationServer.main(new String[0]);
    }

    SimPathsVisualiser(Path root, SessionStorage storage, Calculator calculator) {
        this.root = root.toAbsolutePath().normalize();
        this.storage = storage;
        this.calculator = calculator;
    }

    static SimPathsVisualiser current() { return session; }
    Result result(UUID id) { return results.get(id); }

    WebBuildQueue.Preparation preparation(boolean overlapEnabled) {
        var id = latest;
        var result = id == null ? null : results.get(id);
        long pending = results.values().stream()
                .filter(r -> r.phase() == Phase.QUEUED || r.phase() == Phase.PREPARING).count();
        boolean failed = result != null && (result.phase() == Phase.FAILED
                || result.phase() == Phase.LOW_STORAGE || result.phase() == Phase.BUSY);
        return new WebBuildQueue.Preparation(pending > 0, overlapEnabled && shortRun && pending == 1, failed);
    }

    // Called inside End. Reserve before returning, but leave all I/O to the worker.
    void submit(CompletedRun run, SimPathsCollector collector) {
        UUID id = run.id();
        if (results.putIfAbsent(id, new Result(Phase.QUEUED, PENDING)) != null) return;
        var inputs = SimPathsVisualiserInputs.reserve(run, collector);
        shortRun = inputs.status() == PENDING && (long) inputs.endYear - inputs.startYear < 8;
        latest = id;
        if (inputs.status() != PENDING) {
            results.put(id, new Result(Phase.UNAVAILABLE, inputs.status()));
            return;
        }
        try {
            worker.execute(new Job(run, inputs));
        } catch (RejectedExecutionException full) {
            inputs.close();
            results.put(id, new Result(Phase.BUSY, PENDING));
        }
    }

    private final class Job implements Runnable {
        private final CompletedRun run;
        private final SimPathsVisualiserInputs inputs;

        Job(CompletedRun run, SimPathsVisualiserInputs inputs) {
            this.run = run;
            this.inputs = inputs;
        }

        void cancel() {
            inputs.close();
            results.put(run.id(), new Result(Phase.FAILED, inputs.status()));
        }

        @Override public void run() {
            results.put(run.id(), new Result(Phase.PREPARING, PENDING));
            Phase outcome = Phase.FAILED;
            try (inputs) {
                inputs.validate();
                if (inputs.status() != AVAILABLE) outcome = Phase.UNAVAILABLE;
                else if (!hasCapacity()) outcome = Phase.LOW_STORAGE;
                else {
                    publish(run, inputs);
                    outcome = Phase.READY;
                }
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            } catch (Exception failure) {
                // Never send file paths, input values or child diagnostics to the web console.
                System.err.println("Visualiser preparation failed (" + failure.getClass().getSimpleName() + ")");
            } finally {
                results.put(run.id(), new Result(outcome, inputs.status()));
                if (outcome == Phase.FAILED || outcome == Phase.LOW_STORAGE)
                    SimulationServer.addLogMessage("Visualiser preparation failed for run " + run.runNumber()
                            + (outcome == Phase.LOW_STORAGE ? " because storage is low." : ".")
                            + " Earlier results remain available.");
            }
        }
    }

    private boolean hasCapacity() throws IOException {
        var status = storage.status();
        // A completed run can still publish when the session has too little space for another Build.
        long free = Files.getFileStore(root.getParent()).getUsableSpace();
        if (status.get("remainingBytes") instanceof Long remaining) free = Math.min(free, remaining);
        // Leave 512 MiB for the session after up to 192 MiB of aggregate files.
        return free >= 704 * MIB;
    }

    private void publish(CompletedRun run, SimPathsVisualiserInputs inputs) throws Exception {
        var privateDir = PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------"));
        if (!Files.exists(root, LinkOption.NOFOLLOW_LINKS)) Files.createDirectory(root, privateDir);
        if (!Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS) || !root.toRealPath().equals(root))
            throw new IOException("Invalid Visualiser directory");
        Path destination = root.resolve(run.id().toString());
        Path work = Files.createTempDirectory(root, ".preparing-", privateDir);
        try {
            calculator.prepare(run, inputs, work);
            Path result = work.resolve("result");
            var receipt = JSON.readTree(result.resolve("receipt.json").toFile());
            if (!run.id().toString().equals(receipt.path("run_id").asText())
                    || !digest(result.resolve("published.json")).equals(receipt.path("sha256").asText())
                    || !digest(result.resolve("sections/index.json")).equals(receipt.path("index_sha256").asText()))
                throw new IOException("Mismatched publication");
            if (Thread.interrupted()) throw new InterruptedException();
            String receiptDigest = digest(result.resolve("receipt.json"));
            Files.move(result, destination, StandardCopyOption.ATOMIC_MOVE);
            receipts.put(run.id(), receiptDigest);
        } finally {
            try (var files = Files.walk(work)) {
                for (Path path : files.sorted(Comparator.reverseOrder()).toList()) Files.deleteIfExists(path);
            }
        }
    }

    final class Charts implements SimulationServer.RunResults {
        private final Path runtime;
        Charts(Path runtime) { this.runtime = runtime; }

        @Override public List<Map<String, Object>> runs(List<CompletedRun> completed) {
            return completed.stream().map(run -> {
                var result = results.getOrDefault(run.id(), new Result(Phase.FAILED, PENDING));
                return Map.<String,Object>of("id", run.id().toString(), "number", run.runNumber(),
                        "phase", result.phase().name(), "inputs", result.inputs().name());
            }).toList();
        }

        @Override public byte[] read(UUID id, Map<String, String> selection) throws Exception {
            var result = results.get(id);
            if (result == null || result.phase() != Phase.READY) return null;
            if (!reader.tryAcquire(2, TimeUnit.SECONDS)) throw new IOException("Reader busy");
            try {
                var command = new ProcessBuilder("python3", "-I", "-B", "-S", runtime.resolve("read.py").toString(),
                        receipts.get(id));
                command.environment().keySet().retainAll(java.util.Set.of("PATH"));
                command.directory(root.resolve(id.toString()).toFile()).redirectError(ProcessBuilder.Redirect.DISCARD);
                Process child = command.start();
                try {
                    try (var stdin = child.getOutputStream()) { JSON.writeValue(stdin, selection); }
                    int limit = selection.isEmpty() ? 512 * 1024 : 8 * 1024 * 1024;
                    // Let the reading thread own stdout so a timeout can terminate the
                    // helper before waiting for a blocked pipe read to complete.
                    var output = new FutureTask<>(() -> {
                        try (var stdout = child.getInputStream()) { return stdout.readNBytes(limit + 1); }
                    });
                    Thread.startVirtualThread(output);
                    byte[] bytes = output.get(10, TimeUnit.SECONDS);
                    if (bytes.length == 0 || bytes.length > limit ||
                            !child.waitFor(1, TimeUnit.SECONDS) || child.exitValue() != 0)
                        throw new IOException("Chart could not be read");
                    return bytes;
                } finally {
                    if (child.isAlive()) child.destroyForcibly().waitFor();
                }
            } finally {
                reader.release();
            }
        }
    }

    private static String digest(Path file) throws Exception {
        MessageDigest sha = MessageDigest.getInstance("SHA-256");
        try (var source = new DigestInputStream(Files.newInputStream(file, LinkOption.NOFOLLOW_LINKS), sha)) {
            source.transferTo(OutputStream.nullOutputStream());
        }
        return HexFormat.of().formatHex(sha.digest());
    }

    static Calculator process(Path runtime) {
        return (run, inputs, work) -> {
            var command = new ProcessBuilder("python3", "-I", "-B", "-S", runtime.resolve("prepare.py").toString(),
                    inputs.csvDirectory().toString(), run.id().toString(), Integer.toString(run.runNumber()),
                    Long.toString(inputs.seed), Integer.toString(inputs.startYear),
                    Integer.toString(inputs.endYear));
            command.environment().keySet().retainAll(java.util.Set.of("PATH"));
            command.directory(work.toFile()).redirectOutput(ProcessBuilder.Redirect.DISCARD)
                    .redirectError(ProcessBuilder.Redirect.DISCARD);
            Process child = command.start();
            try {
                child.getOutputStream().close();
                if (!child.waitFor(660, TimeUnit.SECONDS) || child.exitValue() != 0)
                    throw new IOException("Visualiser worker failed");
            } finally {
                if (child.isAlive()) {
                    var descendants = child.descendants().toList();
                    child.destroyForcibly();
                    descendants.forEach(ProcessHandle::destroyForcibly);
                    child.waitFor();
                }
            }
        };
    }

    @Override public void close() {
        for (var queued : worker.shutdownNow()) ((Job) queued).cancel();
        try {
            worker.awaitTermination(5, TimeUnit.SECONDS);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
        }
    }
}
