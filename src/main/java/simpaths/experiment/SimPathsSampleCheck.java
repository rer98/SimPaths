/* (C) Copyright 2026, by Ross Richardson
 * Release-only comparison of independently built UK runs before publishing a saved sample.
 * @author ross richardson
 */
package simpaths.experiment;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.*;
import java.nio.file.*;
import java.security.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicBoolean;
import microsim.engine.SimulationEngine;
import microsim.event.SystemEventType;
import microsim.gui.GuiUtils;
import microsim.web.server.CsvRecordReader;
import simpaths.data.Parameters;
import simpaths.model.SimPathsModel;
import static simpaths.experiment.SimPathsPreparedDefaults.*;

final class SimPathsSampleCheck {
    private static final ObjectMapper JSON = new ObjectMapper();
    record Result(Map<String,String> settings, String population, Map<String,String> exports) {}
    private SimPathsSampleCheck() {}

    // Each mode runs in a fresh JVM. Only "save" may create a sample database.
    static void run(String mode, int year) throws Exception {
        boolean save = mode.equals("save"), reload = mode.equals("reload");
        GuiUtils.setWebMode(true);
        Parameters.setTrainingFlag(false);
        var config = SimPathsStartupConfig.userData(year);
        SimPathsSetupService.registerConverters();
        SimPathsStart.configureWeb(config);
        SimPathsModel.setPersistPopulation(save);
        if (save) {
            if (Files.exists(Path.of(SAMPLE))) throw new IOException("Sample already exists");
            SimPathsModel.setPersistDatabasePath(Path.of("sample").toAbsolutePath().toString());
        }
        var engine = SimulationEngine.getInstance();
        var ended = new AtomicBoolean();
        engine.addEngineListener(event -> { if (event == SystemEventType.End) ended.set(true); });
        engine.reset();
        engine.setExperimentBuilder(new SimPathsStart());
        engine.setup();
        var model = (SimPathsModel) engine.getManager(SimPathsModel.class.getCanonicalName());
        if (!Boolean.TRUE.equals(model.getFixRandomSeed()) || model.getEndYear() <= year)
            throw new IOException("A fixed seed and at least two simulation years are required");
        var settings = parameters(model);
        if (reload) {
            Files.copy(Path.of(SAMPLE), Path.of("check.mv.db"));
            model.setUserDataPreparation(() -> {
                model.enablePreparedDonorLookup();
                return Path.of("check").toAbsolutePath().toString();
            });
        } else {
            model.enablePreparedDonorLookup();
        }
        engine.buildModels();
        var digest = MessageDigest.getInstance("SHA-256");
        try (var out = new DataOutputStream(new DigestOutputStream(OutputStream.nullOutputStream(), digest))) {
            for (var unit : model.getBenefitUnits()) {
                for (var person : unit.getMembers()) {
                    out.writeLong(unit.getHousehold().getId());
                    out.writeLong(unit.getId());
                    out.writeLong(person.getId());
                    out.writeUTF(String.valueOf(person.getIdPersOriginal()));
                    out.writeLong(person.getSeed());
                }
            }
        }
        var initial = HexFormat.of().formatHex(digest.digest());
        var exports = new TreeMap<String,String>();
        if (!save) {
            for (int steps = 0; !ended.get(); steps++) {
                if (steps > 1_000_000) throw new IOException("Simulation did not finish");
                engine.step();
            }
            if (model.getYear() != config.endYear()+1) throw new IOException("Incomplete simulation");
            Path csv = Path.of(engine.getCurrentExperiment().getOutputFolder(), "csv");
            try (var files = Files.list(csv)) {
                for (var file : files.filter(f -> f.toString().endsWith(".csv")).toList())
                    exports.put(file.getFileName().toString(), export(file, reload, year, config.endYear()));
            }
            if (exports.size() != 9 || !exports.keySet().containsAll(List.of("Person.csv","Household.csv","BenefitUnit.csv")))
                throw new IOException("Review the expected UK CSV inventory");
        }
        JSON.writeValue(Path.of(mode+".json").toFile(), new Result(settings, initial, exports));
    }

    // Keep row order and all values, including benefit flags. Normalise only
    // the documented origin of the initial people and the column order.
    static String export(Path file, boolean reload, int first, int last) throws Exception {
        var digest = MessageDigest.getInstance("SHA-256");
        boolean people = file.getFileName().toString().equals("Person.csv");
        var years = new HashSet<Integer>();
        try (var csv = new CsvRecordReader(Files.newBufferedReader(file), ',');
             var out = new DataOutputStream(new DigestOutputStream(OutputStream.nullOutputStream(), digest))) {
            var header = csv.readRecord();
            if (header == null || new HashSet<>(header).size() != header.size()) throw new IOException("Invalid export");
            var columns = new ArrayList<>(header);
            Collections.sort(columns);
            int[] indices = columns.stream().mapToInt(header::indexOf).toArray();
            for (var name : columns) out.writeUTF(name);
            int entry = header.indexOf("demEnterSample"), time = header.indexOf("time");
            int count = 0, initial = 0;
            for (var row = csv.readRecord(); row != null; row = csv.readRecord()) {
                if (row.size() != header.size()) throw new IOException("Incomplete export");
                count++;
                if (people) {
                    int year = (int) Double.parseDouble(row.get(time));
                    years.add(year);
                    if (year == first && row.get(entry).equals(reload ? "ProcessedInputData" : "InputData")) initial++;
                    if (reload && row.get(entry).equals("ProcessedInputData")) row.set(entry,"InputData");
                }
                for (int index : indices) out.writeUTF(row.get(index));
            }
            if (count == 0 || (people && (initial == 0 || !years.containsAll(
                    java.util.stream.IntStream.rangeClosed(first,last).boxed().toList()))))
                throw new IOException("Unconfirmed sample origin or missing exports");
        }
        return HexFormat.of().formatHex(digest.digest());
    }

    static Map<String,String> verify(int year) throws IOException {
        Result ordinary = JSON.readValue(Path.of("ordinary.json").toFile(), Result.class);
        Result save = JSON.readValue(Path.of("save.json").toFile(), Result.class);
        Result reload = JSON.readValue(Path.of("reload.json").toFile(), Result.class);
        return compare(year, ordinary, save, reload);
    }

    static Map<String,String> compare(int year, Result ordinary, Result save, Result reload) throws IOException {
        if (!String.valueOf(year).equals(ordinary.settings().get("startYear"))
                || !ordinary.settings().equals(save.settings()) || !ordinary.settings().equals(reload.settings())
                || !ordinary.population().equals(save.population()) || !ordinary.population().equals(reload.population()))
            throw new IOException("Initial people, order, seeds or settings differ. Keep sample reuse disabled.");
        if (ordinary.exports().isEmpty() || !ordinary.exports().equals(reload.exports()))
            throw new IOException("Simulation exports differ. Keep sample reuse disabled.");
        return ordinary.settings();
    }
}
