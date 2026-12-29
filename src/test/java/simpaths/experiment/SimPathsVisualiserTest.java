/* (C) Copyright 2026, by Ross Richardson
 * Verify SingleRun worker isolation, file lifetime and publication under failure.
 * @author ross richardson
 */
package simpaths.experiment;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.HexFormat;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import microsim.data.GUIParameterHistory;
import microsim.data.StorageProtection;
import microsim.web.server.CompletedRun;
import microsim.web.server.SessionStorage;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import simpaths.model.SimPathsModel;
import simpaths.model.enums.Country;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static simpaths.experiment.SimPathsVisualiser.Phase.*;

class SimPathsVisualiserTest {
    @TempDir Path directory;

    private final SimPathsModel model = new SimPathsModel(Country.UK, 2019);
    private final SimPathsCollector collector = new SimPathsCollector(model);

    private CompletedRun run(int number) throws Exception {
        model.setEndYear(2020);
        var path = directory.resolve("output/" + number);
        var csv = Files.createDirectories(path.resolve("csv"));
        Files.writeString(csv.resolve("Person.csv"), "run,time,id_Person,idBu,wgt\n"
                + number + ",2019,1,1,1\n" + number + ",2020,1,1,1");
        Files.writeString(csv.resolve("BenefitUnit.csv"), "run,time,id_BenefitUnit\n"
                + number + ",2019,1\n" + number + ",2020,1");
        return new CompletedRun(UUID.randomUUID(), number, 606, Instant.now(), path,
                GUIParameterHistory.capture(model, collector));
    }

    private Path root() { return directory.resolve("private"); }
    private Path result(CompletedRun run) { return root().resolve(run.id().toString()); }
    private SessionStorage storage() { return new SessionStorage(directory, 0, 0, 0); }

    private static void waitFor(SimPathsVisualiser worker, CompletedRun run,
                                SimPathsVisualiser.Phase expected) throws Exception {
        long end = System.nanoTime() + TimeUnit.SECONDS.toNanos(8);
        while (System.nanoTime() < end) {
            var phase = worker.result(run.id()).phase();
            if (phase != QUEUED && phase != PREPARING) break;
            Thread.sleep(10);
        }
        assertEquals(expected, worker.result(run.id()).phase());
    }

    private static void writeResult(CompletedRun run, Path work) throws Exception {
        Path result = work.resolve("result");
        Files.createDirectories(result.resolve("sections"));
        byte[] bytes = "{}".getBytes(java.nio.charset.StandardCharsets.UTF_8);
        String sha = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        Files.write(result.resolve("published.json"), bytes);
        Files.write(result.resolve("sections/index.json"), bytes);
        Files.writeString(result.resolve("receipt.json"),
                "{\"run_id\":\"" + run.id() + "\",\"sha256\":\"" + sha + "\",\"index_sha256\":\"" + sha + "\"}");
    }

    @Test void serialPreparationProtectsQueuedInputsAndIsolatesAFailedRun() throws Exception {
        var first = run(1);
        var second = run(2);
        var third = run(3);
        var calls = new AtomicInteger();
        var started = new CountDownLatch(1);
        var finish = new CountDownLatch(1);
        try (var worker = new SimPathsVisualiser(root(), storage(), (run, inputs, work) -> {
            calls.incrementAndGet();
            if (run == first) {
                started.countDown();
                if (!finish.await(6, TimeUnit.SECONDS)) throw new IOException();
            }
            if (run == second) {
                Files.writeString(work.resolve("metrics.json"), "private");
                throw new IOException("failed after calculation");
            }
            writeResult(run, work);
        })) {
            worker.submit(first, collector);
            assertTrue(started.await(5, TimeUnit.SECONDS));
            worker.submit(first, collector);
            assertTrue(worker.preparation(false).active());
            assertFalse(worker.preparation(false).canOverlap());
            assertTrue(worker.preparation(true).canOverlap());
            worker.submit(second, collector);
            assertFalse(worker.preparation(true).canOverlap());
            assertEquals(QUEUED, worker.result(second.id()).phase());
            assertFalse(Files.exists(result(first)));
            assertEquals(1, calls.get());
            for (var run : new CompletedRun[]{first, second}) {
                assertFalse(StorageProtection.reasons(run.directory().resolve("csv/Person.csv")).isEmpty());
                assertFalse(StorageProtection.reasons(run.directory().resolve("csv/BenefitUnit.csv")).isEmpty());
            }
            finish.countDown();
            waitFor(worker, first, READY);
            waitFor(worker, second, FAILED);
            assertFalse(worker.preparation(true).active());
            assertTrue(worker.preparation(true).failed());
            worker.submit(third, collector);
            waitFor(worker, third, READY);
            assertEquals(3, calls.get());
            assertTrue(Files.exists(result(first).resolve("sections/index.json")));
            assertEquals(READY, worker.result(first.id()).phase());
            assertFalse(Files.exists(result(second)));
            assertTrue(Files.exists(result(third)));
            try (var files = Files.list(root())) { assertEquals(2, files.count()); }
            for (var run : new CompletedRun[]{first, second, third}) {
                assertTrue(StorageProtection.reasons(run.directory().resolve("csv/Person.csv")).isEmpty());
                assertTrue(Files.exists(run.directory().resolve("csv/BenefitUnit.csv")));
            }
        }
    }

    @Test void disabledIncompleteAndLowStorageSkipCalculation() throws Exception {
        var disabled = run(1);
        var incomplete = run(2);
        Files.delete(incomplete.directory().resolve("csv/Person.csv"));
        var valid = run(3);
        try (var worker = new SimPathsVisualiser(root(), new SessionStorage(directory, 100000, 10, 5),
                (run, inputs, work) -> fail("Unexpected calculation"))) {
            collector.setExportToCSV(false);
            worker.submit(disabled, collector);
            collector.setExportToCSV(true);
            worker.submit(incomplete, collector);
            worker.submit(valid, collector);
            waitFor(worker, disabled, UNAVAILABLE);
            assertEquals(SimPathsVisualiserInputs.Status.CSV_DISABLED, worker.result(disabled.id()).inputs());
            waitFor(worker, incomplete, UNAVAILABLE);
            waitFor(worker, valid, LOW_STORAGE);
            var charts = worker.new Charts(directory);
            var summary = charts.runs(java.util.List.of(disabled, incomplete, valid));
            assertEquals(3, summary.size());
            assertEquals(java.util.Set.of("id", "number", "phase", "inputs"), summary.getFirst().keySet());
            assertEquals("CSV_DISABLED", summary.getFirst().get("inputs"));
            assertEquals("LOW_STORAGE", summary.getLast().get("phase"));
            assertNull(charts.read(valid.id(), java.util.Map.of()));
            assertNull(charts.read(UUID.randomUUID(), java.util.Map.of()));
            assertTrue(StorageProtection.reasons(valid.directory().resolve("csv/Person.csv")).isEmpty());
            assertFalse(Files.exists(root()));
        }
    }

    @Test void completedResultsUseTheirOwnStorageThresholdWhenAnotherBuildIsBlocked() throws Exception {
        var session = mock(SessionStorage.class);
        long minimum = 704L * 1024 * 1024;
        when(session.status())
                .thenReturn(Map.of("buildBlocked", true, "remainingBytes", minimum))
                .thenReturn(Map.of("buildBlocked", true, "remainingBytes", minimum - 1));
        var first = run(1);
        var second = run(2);
        try (var worker = new SimPathsVisualiser(root(), session,
                (run, inputs, work) -> writeResult(run, work))) {
            worker.submit(first, collector);
            waitFor(worker, first, READY);
            worker.submit(second, collector);
            waitFor(worker, second, LOW_STORAGE);
            assertTrue(Files.exists(result(first).resolve("receipt.json")));
            assertFalse(Files.exists(result(second)));
        }
    }

    @Test void changedIndexCannotBecomeReady() throws Exception {
        var run = run(1);
        try (var worker = new SimPathsVisualiser(root(), storage(), (r, inputs, work) -> {
            writeResult(r, work);
            Files.writeString(work.resolve("result/sections/index.json"), "changed");
        })) {
            worker.submit(run, collector);
            waitFor(worker, run, FAILED);
            assertFalse(Files.exists(result(run)));
        }
    }

    @Test void shutdownReleasesQueuedAndActiveClaims() throws Exception {
        var active = run(1);
        var queued = run(2);
        var started = new CountDownLatch(1);
        try (var worker = new SimPathsVisualiser(root(), storage(), (run, inputs, work) -> {
            started.countDown();
            new CountDownLatch(1).await();
        })) {
            worker.submit(active, collector);
            assertTrue(started.await(5, TimeUnit.SECONDS));
            worker.submit(queued, collector);
        }
        assertTrue(StorageProtection.reasons(active.directory().resolve("csv/Person.csv")).isEmpty());
        assertTrue(StorageProtection.reasons(queued.directory().resolve("csv/Person.csv")).isEmpty());
    }
}
