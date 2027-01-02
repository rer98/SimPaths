/* (C) Copyright 2026, by Ross Richardson
 * Optional, bounded numeric observations around an unchanged scientific main.
 * Selected at process launch; never forces GC or changes model events/seeds.
 * @author ross richardson
 */
package simpaths.experiment;

import java.io.PrintStream;
import java.lang.management.ManagementFactory;
import java.lang.management.MemoryUsage;
import java.lang.reflect.InvocationTargetException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.util.Arrays;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import microsim.engine.SimulationEngine;
import microsim.engine.SimulationManager;
import microsim.event.SystemEventType;
import simpaths.model.SimPathsModel;

/** Monitoring is deliberately absent from the ordinary, unwrapped launch. */
public final class SimPathsPerformanceRun {
    private static final long START = System.nanoTime();
    private static final ArrayBlockingQueue<String> EVENTS = new ArrayBlockingQueue<>(64);
    private static final String STOP = "";
    private static Context context = new Context("setup", 0, 0, -1, 0);
    private static volatile SimulationEngine watched;
    private static long sequence;
    private static long dropped;
    private static volatile boolean failed;
    private static volatile boolean finishing;
    private static Path destination;
    private static final long MAX_BYTES = 1024 * 1024;
    private record Context(String phase, int repetition, int year, int population, long observed) {}

    private static long elapsed() { return (System.nanoTime()-START)/1_000_000; }

    // Called only on the model's thread. Collection size is constant-time;
    // the sampler never traverses or concurrently inspects model collections.
    private static void progress(String line) {
        if (failed || line == null || line.length()>160 ||
                !(line.startsWith("Starting year ") || line.startsWith("Finished year "))) return;
        try {
            SimulationEngine engine=SimulationEngine.getInstance();
            for (SimulationManager manager:engine.getModelArray()) {
                if (!(manager instanceof SimPathsModel model)) continue;
                if (watched!=engine) {
                    watched=engine;
                    engine.getEngineListeners().add(0,event -> {
                        if (event==SystemEventType.End) {
                            boundary(new Context("between_repetitions",engine.getCurrentRunNumber(),0,-1,elapsed()));
                            watched=null;
                        }
                    });
                }
                boundary(new Context(line.startsWith("Starting")?"annual":"output",
                    engine.getCurrentRunNumber(),model.getYear(),
                    model.getPersons()==null?-1:model.getPersons().size(),elapsed()));
                return;
            }
        } catch (Exception error) { failed=true; }
    }

    private static String fields(Context c) {
        return "\"phase\":\""+c.phase()+"\",\"repetition\":"+c.repetition()+",\"year\":"+c.year()
            +",\"population\":"+(c.population()<0?"null":c.population())
            +",\"population_observed_ms\":"+c.observed();
    }

    private static String snapshot(Context current) {
        return "\"observed_epoch_ms\":"+System.currentTimeMillis()+",\"elapsed_ms\":"+elapsed()+","+
            fields(current)+metrics();
    }

    // Serialize only capture and enqueue. The timer reuses the last model observation.
    private static synchronized void boundary(Context update) {
        if (failed || finishing) return;
        try {
            if (update!=null) context=update;
            if (!EVENTS.offer(snapshot(context))) dropped++;
        } catch (Exception error) { failed=true; }
    }

    // The sole writer waits for any capture already in progress before draining.
    private static synchronized String lastSnapshot() {
        return snapshot(new Context("finished",context.repetition(),0,-1,elapsed()));
    }

    private static void write(String fields) {
        if (failed) return;
        try {
            if (Files.exists(destination,LinkOption.NOFOLLOW_LINKS) &&
                    (!Files.isRegularFile(destination,LinkOption.NOFOLLOW_LINKS) || Files.isSymbolicLink(destination)))
                throw new IllegalStateException("Unsafe measurement output");
            if (Files.exists(destination) && Files.size(destination)>=MAX_BYTES-8192)
                Files.move(destination,destination.resolveSibling(".performance-java.previous"),
                    StandardCopyOption.REPLACE_EXISTING);
            String line="{\"sequence\":"+(sequence++)+","+fields+"}\n";
            Files.writeString(destination,line,StandardCharsets.UTF_8,
                StandardOpenOption.CREATE,StandardOpenOption.APPEND,LinkOption.NOFOLLOW_LINKS);
        } catch (Exception error) { failed=true; }
    }

    private static String metrics() {
            MemoryUsage heap=ManagementFactory.getMemoryMXBean().getHeapMemoryUsage();
            long gcMs=0,gcCount=0;
            boolean gcKnown=true;
            for (var gc:ManagementFactory.getGarbageCollectorMXBeans()) {
                if (gc.getCollectionTime()<0 || gc.getCollectionCount()<0) gcKnown=false;
                else { gcMs+=gc.getCollectionTime(); gcCount+=gc.getCollectionCount(); }
            }
            long cpu=ManagementFactory.getOperatingSystemMXBean() instanceof com.sun.management.OperatingSystemMXBean bean
                ? bean.getProcessCpuTime():-1;
            return ",\"heap_used_bytes\":"+heap.getUsed()+",\"heap_committed_bytes\":"+heap.getCommitted()
                +",\"heap_max_bytes\":"+(heap.getMax()<0?"null":heap.getMax())
                +",\"nonheap_used_bytes\":"+ManagementFactory.getMemoryMXBean().getNonHeapMemoryUsage().getUsed()
                +",\"gc_ms\":"+(gcKnown?gcMs:"null")+",\"gc_count\":"+(gcKnown?gcCount:"null")
                +",\"process_cpu_ns\":"+(cpu<0?"null":cpu)+",\"dropped\":"+dropped;
    }

    private static void writeEvents() {
        try {
            while (!failed && !finishing) {
                String event=EVENTS.take();
                if (event!=STOP) write(event);
            }
            if (failed) return;
            String last=lastSnapshot();
            String event;
            while (!failed && (event=EVENTS.poll())!=null) {
                if (event!=STOP) write(event);
            }
            write(last);
        } catch (InterruptedException stopped) {
            failed=true;
            Thread.currentThread().interrupt();
        } catch (Exception error) { failed=true; }
    }

    private static void finish(Thread writer) {
        finishing=true;
        // Wake a waiting writer. A full queue already guarantees a wakeup.
        // Never interrupt an append or do file I/O on the shutdown thread.
        EVENTS.offer(STOP);
        try {
            writer.join(2000);
            if (writer.isAlive()) failed=true;
        } catch (InterruptedException stopped) {
            failed=true;
            Thread.currentThread().interrupt();
        }
    }

    public static void main(String[] args) throws Throwable {
        if (args.length<1) throw new IllegalArgumentException("Supply the scientific main class");
        try {
            long interval=Long.parseLong(System.getProperty("simpaths.performance.seconds","15"));
            if (interval<5 || interval>300) throw new IllegalArgumentException("Invalid review interval");
            destination=Path.of(System.getProperty("simpaths.performance.directory","/work"),".performance-java.jsonl");
            PrintStream original=System.out;
            System.setOut(new PrintStream(original,true,StandardCharsets.UTF_8) {
                @Override public void println(String line) { original.println(line); progress(line); }
            });
            boundary(null);
            Thread writer=new Thread(SimPathsPerformanceRun::writeEvents,"performance-numeric-writer");
            writer.setDaemon(true);
            Runtime.getRuntime().addShutdownHook(new Thread(() -> finish(writer),"performance-finish"));
            writer.start();
            Thread sampler=new Thread(() -> {
                try {
                    while (!failed && !finishing) {
                        TimeUnit.SECONDS.sleep(interval);
                        boundary(null);
                    }
                } catch (InterruptedException stopped) {
                    failed=true;
                    Thread.currentThread().interrupt();
                }
            },"performance-numeric-sampler");
            sampler.setDaemon(true); sampler.start();
        } catch (Exception error) { failed=true; }
        // Monitoring failures never swallow, replace or create scientific errors.
        try { Class.forName(args[0]).getMethod("main",String[].class).invoke(null,(Object)Arrays.copyOfRange(args,1,args.length)); }
        catch (InvocationTargetException error) { throw error.getCause(); }
    }
}
