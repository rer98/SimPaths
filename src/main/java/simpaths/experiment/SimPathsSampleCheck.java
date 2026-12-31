/* (C) Copyright 2026, by Ross Richardson
 * Release-only comparison of independently built UK runs before publishing a saved sample.
 * @author ross richardson
 */
package simpaths.experiment;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.*;
import java.math.BigDecimal;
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
    // UK 2026.12.24. The nine scheduled exports use time, the eight ledgers use year.
    private static final Set<String> ANNUAL = Set.of(
            "AlignmentStatistics.csv", "BenefitUnit.csv", "DemographicStatistics.csv",
            "HealthStatistics.csv", "Household.csv", "LabourStatistics.csv", "Person.csv",
            "WealthIncomeStatistics.csv", "WellbeingByGender.csv");
    private static final String BALANCES = "inheritance_balances.csv";
    private static final String FAMILY = "inheritance_family_links.csv";
    // Require identifying columns even if no events took place. The digest covers every column.
    private static final Map<String, String> LEDGERS = Map.of(
            BALANCES, "total_net_wealth_2015_gbp",
            FAMILY, "valid_parent_references",
            "alignment_wealth_flows.csv", "event",
            "inheritance_death_events.csv", "death_cause",
            "inheritance_orphan_exits.csv", "exit_reason",
            "inheritance_orphan_reassignments.csv", "orphan_id",
            "inheritance_synthetic_matches.csv", "intended_n",
            "inheritance_transfers.csv", "asset");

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
        Map<String,String> exports = Map.of();
        if (!save) {
            for (int steps = 0; !ended.get(); steps++) {
                if (steps > 1_000_000) throw new IOException("Simulation did not finish");
                engine.step();
            }
            if (model.getYear() != config.endYear()+1) throw new IOException("Incomplete simulation");
            Path csv = Path.of(engine.getCurrentExperiment().getOutputFolder(), "csv");
            exports = collectExports(csv, reload, year, config.endYear());
        }
        JSON.writeValue(Path.of(mode+".json").toFile(), new Result(settings, initial, exports));
    }

    private static void checkInventory(Set<String> names) throws IOException {
        var missing = new TreeSet<>(ANNUAL);
        missing.addAll(LEDGERS.keySet());
        var unexpected = new TreeSet<>(names);
        unexpected.removeAll(missing);
        missing.removeAll(names);
        if (!missing.isEmpty() || !unexpected.isEmpty())
            throw new IOException("UK CSV inventory mismatch. Missing " + missing + ", unexpected " + unexpected);
    }

    static Map<String,String> collectExports(Path directory, boolean reload, int first, int last) throws IOException {
        var names = new TreeSet<String>();
        try (var files = Files.list(directory)) {
            files.map(path -> path.getFileName().toString())
                    .filter(name -> name.toLowerCase(Locale.ROOT).endsWith(".csv")).forEach(names::add);
        }
        checkInventory(names);
        var exports = new TreeMap<String,String>();
        for (String name : names)
            exports.put(name, export(directory.resolve(name), reload, first, last));
        return exports;
    }

    private static void checkHeader(String name, List<String> header) throws IOException {
        if (header == null || header.stream().anyMatch(String::isBlank)
                || new HashSet<>(header).size() != header.size())
            throw new IOException("Invalid header in " + name);
        if (ANNUAL.contains(name)) {
            if (!header.containsAll(List.of("run", "time")))
                throw new IOException("Missing run or time in " + name);
            if (name.equals("Person.csv") && !header.containsAll(List.of(
                    "demEnterSample", "yBenUCReceivedFlag", "yBenNonUCReceivedFlag")))
                throw new IOException("Missing sample origin or receipt flags in " + name);
            if (name.equals("BenefitUnit.csv") && !header.containsAll(List.of(
                    "yBenUCReceivedFlag", "yBenLegacyReceivedFlag")))
                throw new IOException("Missing receipt flags in " + name);
        } else if (!LEDGERS.containsKey(name) || !header.contains("year") || !header.contains(LEDGERS.get(name))
                || header.contains("time") || header.contains("run")) {
            throw new IOException("Unexpected ledger columns in " + name);
        }
    }

    // Keep row order and all values, including benefit flags. Normalise only
    // the documented origin of the initial people and the column order.
    static String export(Path file, boolean reload, int first, int last) throws IOException {
        String name = file.getFileName().toString();
        boolean people = name.equals("Person.csv"), annual = ANNUAL.contains(name);
        boolean family = name.equals(FAMILY);
        if (last < first) throw new IOException("Invalid simulation period");
        var years = new HashSet<Integer>();
        try (var csv = new CsvRecordReader(Files.newBufferedReader(file), ',');
             var stream = new DigestOutputStream(OutputStream.nullOutputStream(), MessageDigest.getInstance("SHA-256"));
             var out = new DataOutputStream(stream)) {
            var header = csv.readRecord();
            checkHeader(name, header);
            int entry = header.indexOf("demEnterSample"), time = header.indexOf(annual ? "time" : "year");
            var columns = new ArrayList<>(header);
            Collections.sort(columns);
            int[] indices = columns.stream().mapToInt(header::indexOf).toArray();
            out.writeInt(columns.size());
            for (var column : columns) out.writeUTF(column);
            int count = 0, initial = 0;
            for (var row = csv.readRecord(); row != null; row = csv.readRecord()) {
                count++;
                if (row.size() != header.size()) throw new IOException("Incomplete record in " + name + " at row " + count);
                int year;
                try {
                    year = new BigDecimal(row.get(time)).intValueExact();
                } catch (NumberFormatException | ArithmeticException invalid) {
                    throw new IOException("Invalid year in " + name + " at row " + count, invalid);
                }
                if (year < first || year > last || (family && year != first))
                    throw new IOException("Unexpected year " + year + " in " + name);
                years.add(year);
                if (people) {
                    if (year == first && row.get(entry).equals(reload ? "ProcessedInputData" : "InputData")) initial++;
                    if (reload && row.get(entry).equals("ProcessedInputData")) row.set(entry,"InputData");
                }
                for (int index : indices) out.writeUTF(row.get(index));
            }
            // Family links are audited once. Event logs may consist solely of a header.
            if ((annual || name.equals(BALANCES)) && years.size() != last - first + 1)
                throw new IOException("Missing annual observations in " + name);
            if (family && count != 1) throw new IOException("Expected one initial family audit in " + name);
            if (people && initial == 0) throw new IOException("Unconfirmed sample origin in " + name);
            return HexFormat.of().formatHex(stream.getMessageDigest().digest());
        } catch (NoSuchAlgorithmException impossible) {
            throw new AssertionError(impossible);
        }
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
        // Recheck the saved receipts as well. Two matching old nine-file receipts must fail.
        checkInventory(ordinary.exports().keySet());
        checkInventory(reload.exports().keySet());
        for (var entry : ordinary.exports().entrySet()) {
            if (entry.getValue() == null || !entry.getValue().equals(reload.exports().get(entry.getKey())))
                throw new IOException("Simulation exports differ in " + entry.getKey() + ". Keep sample reuse disabled.");
        }
        return ordinary.settings();
    }
}
