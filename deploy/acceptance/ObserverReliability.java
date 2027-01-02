/* (C) Copyright 2026, by Ross Richardson
 * Fictional launcher for deterministic observer storage faults and JVM shutdown tests.
 * @author ross richardson
 */
import java.lang.reflect.Field;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;
import microsim.engine.SimulationEngine;
import microsim.event.SystemEventType;
import simpaths.experiment.SimPathsPerformanceRun;

public final class ObserverReliability {
    private static Field field(String name) throws Exception {
        Field f=SimPathsPerformanceRun.class.getDeclaredField(name);
        f.setAccessible(true);
        return f;
    }

    private static void await(BooleanSupplier condition) throws InterruptedException {
        long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(12);
        while (!condition.getAsBoolean()) {
            if (System.nanoTime()>=deadline) throw new AssertionError("Fixture wait expired");
            Thread.sleep(5);
        }
    }

    private static void awaitAppend(ObserverOutput output) throws InterruptedException {
        if (!output.entered.await(5,TimeUnit.SECONDS)) throw new AssertionError("Append never reached");
    }

    private static void end() {
        for (var listener:SimulationEngine.getInstance().getEngineListeners())
            listener.accept(SystemEventType.End);
    }

    private static void interruptFinish(ObserverOutput output) {
        // Keep the JVM alive after the interrupted hook until the original writer resumes.
        try {
            await(() -> finishHook()!=null);
            Thread hook=finishHook();
            hook.interrupt();
            hook.join(1000);
            if (hook.isAlive()) throw new AssertionError("Shutdown hook did not return");
            output.release.countDown();
            output.writer.get().join(2000);
            if (output.writer.get().isAlive()) throw new AssertionError("Writer did not exit");
            System.err.println("INTERRUPT VERIFIED");
        } catch (InterruptedException ex) { throw new AssertionError(ex); }
    }

    private static Thread finishHook() {
        for (Thread thread:Thread.getAllStackTraces().keySet())
            if (thread.getName().equals("performance-finish") && thread.getState()==Thread.State.TIMED_WAITING)
                return thread;
        return null;
    }

    private static void releaseDuringShutdown(ObserverOutput output) {
        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            try {
                await(() -> finishHook()!=null);
                output.release.countDown();
            } catch (InterruptedException ex) {throw new AssertionError(ex);}
        }));
    }

    public static void main(String[] args) throws Exception {
        String mode=args[0];
        Field destination=field("destination");
        Path path=(Path)destination.get(null);
        BlockingQueue<?> queue=(BlockingQueue<?>)field("EVENTS").get(null);
        await(() -> {
            try {return Files.exists(path) && Files.readString(path).endsWith("\n");}
            catch (java.io.IOException ex) {return false;}
        });
        if (mode.equals("rotation")) {
            // Produce several MiB without testing saturation in the same case.
            for (int i=0;i<9000;i++) {
                if (queue.remainingCapacity()<2) await(() -> queue.size()<32);
                System.out.println("Starting year 2035");
            }
            System.out.println("RESULT 42");
            return;
        }
        ObserverOutput output=new ObserverOutput(path,mode.startsWith("torn"));
        destination.set(null,output.instrumented());
        if (mode.equals("final-stall")) {
            // Only the final marker can trigger this append.
            Runtime.getRuntime().addShutdownHook(new Thread(() -> {
                try {
                    awaitAppend(output);
                    System.err.println("FINAL APPEND REACHED");
                } catch (InterruptedException ex) {throw new AssertionError(ex);}
            }));
        } else {
            System.out.println("Starting year 2035");
            awaitAppend(output);
            System.out.println("Finished year 2035");
            switch (mode) {
                case "periodic" -> {
                    // While disk I/O is blocked, a real five-second tick must follow the model event.
                    await(() -> queue.size()>=2);
                    end();
                    output.release.countDown();
                }
                case "full", "full-drain" -> {
                    for (int i=1;i<80;i++) System.out.println("Finished year 2035");
                    if (queue.size()!=64) throw new AssertionError("Expected a full queue");
                    if (mode.equals("full-drain")) {
                        releaseDuringShutdown(output);
                    } else {
                        output.release.countDown();
                        await(queue::isEmpty);
                        end();
                    }
                }
                case "torn", "torn-throw" -> {
                    output.release.countDown();
                    output.writer.get().join(3000);
                    if (output.writer.get().isAlive() || !field("failed").getBoolean(null))
                        throw new AssertionError("Writer should stop after an error");
                    end();
                    if (mode.equals("torn-throw")) throw new IllegalStateException("fixture-science-failure");
                }
                case "stalled" -> { /* The writer stays blocked across JVM shutdown. */ }
                case "interrupt" -> Runtime.getRuntime().addShutdownHook(new Thread(() -> interruptFinish(output)));
                case "drain" -> {
                    end();
                    releaseDuringShutdown(output);
                }
                default -> throw new AssertionError(mode);
            }
        }
        System.out.println("RESULT 42");
    }
}
