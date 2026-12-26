/* (C) Copyright 2026, by Ross Richardson
 * Offline image preparation. Run in an empty, disposable directory with public inputs only.
 * @author ross richardson
 */
package simpaths.experiment;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.*;
import java.sql.DriverManager;
import java.util.Map;
import simpaths.data.Parameters;
import simpaths.model.enums.Country;
import simpaths.model.taxes.DonorLookup;
import static simpaths.experiment.SimPathsPreparedDefaults.*;

public final class SimPathsDefaultPackage {
    private static final Path INPUT = Path.of("input");
    private static final Path STATE = Path.of("defaults.json");
    private static final ObjectMapper JSON = new ObjectMapper();

    private SimPathsDefaultPackage() {}

    static void prepare(Path examples, Path jar) throws Exception {
        if (Files.exists(INPUT) || Files.exists(STATE) || Files.exists(LOOKUP))
            throw new IOException("Use an empty build directory");
        var workspace = Path.of("stage").toAbsolutePath();
        var startup = new SimPathsUserDataStartup(examples, workspace);
        startup.initialiseExamples();
        var request = startup.defaultsRequest();
        var schedule = startup.schedule(request);
        var sources = startup.selectedFiles(request);
        int year = Integer.parseInt(request.get("year").toString());
        // Use the same validation, worker, query grants and compaction as a session.
        SimPathsUserDataPreparation.run(INPUT.toAbsolutePath(), workspace, sources, schedule, year, System.out::println);
        var database = INPUT.resolve("input").toAbsolutePath();
        try (var c = DriverManager.getConnection(microsim.web.server.DatabaseQueryAccess.url(database, true), "sa", "");
             var statement = c.createStatement(); var rows = statement.executeQuery("SELECT COUNT(*) FROM PROCESSED")) {
            if (!rows.next() || rows.getLong(1) != 0) throw new IOException("Unexpected saved population");
        }
        Parameters.startYear = year;
        Parameters.setTrainingFlag(false);
        Parameters.readUKMODpolicySchedule(Country.UK, INPUT.resolve("UKMOD/UKMODpolicySchedule.xlsx").toString());
        DonorLookup.prepare(database);
        JSON.writeValue(STATE.toFile(), new Receipt(VERSION, year, hash(jar), schedule, hashes(INPUT, sources.keySet()),
                hashes(INPUT, OUTPUTS), hash(LOOKUP), null, Map.of(),
                SimPathsDonorInflation.read(INPUT.resolve(SimPathsUserDataStartup.ECONOMIC), schedule)));
    }

    private static void publish(Receipt base, Path home, boolean sample) throws Exception {
        String sampleHash = null;
        Map<String,String> settings = Map.of();
        if (sample) {
            settings = SimPathsSampleCheck.verify(base.year());
            sampleHash = hash(Path.of(SAMPLE));
        }
        if (!hashes(INPUT, OUTPUTS).equals(base.outputs()) || !hash(LOOKUP).equals(base.lookup()))
            throw new IOException("Prepared defaults changed during verification");
        Files.createDirectory(home);
        for (String name : OUTPUTS) Files.copy(INPUT.resolve(name), home.resolve(name));
        if (sample) Files.copy(Path.of(SAMPLE), home.resolve(SAMPLE));
        JSON.writeValue(home.resolve("receipt.json").toFile(), new Receipt(VERSION, base.year(), base.jar(),
                base.schedule(), base.inputs(), base.outputs(), base.lookup(), sampleHash, settings, base.inflation()));
    }

    public static void main(String[] args) {
        try {
            if (args[0].equals("prepare")) {
                prepare(Path.of(args[1]), Path.of(args[2]));
            } else {
                var base = JSON.readValue(STATE.toFile(), Receipt.class);
                if (base.version() != VERSION || base.inflation() == null)
                    throw new IOException("Prepare the UK defaults again with the current model.");
                switch (args[0]) {
                    case "ordinary", "save", "reload" -> SimPathsSampleCheck.run(args[0], base.year());
                    case "publish" -> {
                        if (!args[2].equals("true") && !args[2].equals("false"))
                            throw new IllegalArgumentException("Expected true or false");
                        publish(base, Path.of(args[1]), args[2].equals("true"));
                    }
                    default -> throw new IllegalArgumentException("Unexpected image preparation command");
                }
            }
            System.exit(0);
        } catch (Exception failure) {
            failure.printStackTrace();
            System.exit(1);
        }
    }
}
