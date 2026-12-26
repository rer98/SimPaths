/* (C) Copyright 2026, by Ross Richardson
 * Check a packaged UK MultiRun launcher against the expanded comparison settings.
 * @author ross richardson
 */
package simpaths.experiment;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.Objects;
import org.yaml.snakeyaml.Yaml;
import org.yaml.snakeyaml.LoaderOptions;
import org.yaml.snakeyaml.constructor.SafeConstructor;
import simpaths.data.Parameters;
import simpaths.model.SimPathsModel;
import simpaths.model.enums.Country;

public class NativeSettingsTest {
    private static Object read(Class<?> type, Object instance, String name) throws Exception {
        var field = type.getDeclaredField(name);
        field.setAccessible(true);
        return field.get(instance);
    }

    private static Object launcher(String name) throws Exception {
        return read(SimPathsMultiRun.class, null, name);
    }

    private static void check(String field, Object expected, Object actual) {
        if (expected instanceof Number a && actual instanceof Number b) {
            if (a.doubleValue() == b.doubleValue()) return;
        }
        if (!Objects.equals(expected, actual))
            throw new AssertionError(field + " expected " + expected + ", got " + actual);
    }

    private static void checkFields(Map<?, ?> settings, Class<?> type, Object target) throws Exception {
        for (var key : settings.keySet()) {
            String name = (String) key;
            check(type.getSimpleName() + "." + name, settings.get(key), read(type, target, name));
        }
    }

    // Each invocation has its own JVM because the launcher holds static state.
    @SuppressWarnings("unchecked")
    public static void main(String[] args) throws Exception {
        var yaml = new Yaml(new SafeConstructor(new LoaderOptions()));
        Map<String, Object> expected = yaml.load(Files.readString(Path.of(args[1])));
        var parse = SimPathsMultiRun.class.getDeclaredMethod("parseYamlConfig", String[].class);
        parse.setAccessible(true);
        check("YAML", true, parse.invoke(null, (Object) new String[]{"-config", args[0]}));
        SimPathsMultiRun.updateParameters((Map<String, Object>) launcher("parameterArgs"));
        SimPathsMultiRun.updateLocalParameters((Map<String, Object>) launcher("innovationArgs"));
        for (var field : expected.keySet()) {
            if (!field.endsWith("_args") && !field.equals("countryString"))
                check(field, expected.get(field), launcher(field));
        }
        // The native comparison uses a prepared UK database, with UK set by main.
        if (launcher("countryString") != null) check("country", "United Kingdom", launcher("countryString"));
        checkFields((Map<?, ?>) expected.get("innovation_args"), SimPathsMultiRun.class, null);
        checkFields((Map<?, ?>) expected.get("parameter_args"), Parameters.class, null);

        var assign = SimPathsMultiRun.class.getDeclaredMethod("updateLocalParameters", SimPathsModel.class);
        assign.setAccessible(true);
        var runner = new SimPathsMultiRun();
        for (int i = 0; i < 3; i++) {
            var model = new SimPathsModel(Country.UK, (int) launcher("startYear"));
            assign.invoke(runner, model);
            SimPathsMultiRun.updateParameters(model, (Map<String, Object>) launcher("modelArgs"));
            var collector = new SimPathsCollector(model);
            SimPathsMultiRun.updateParameters(collector, (Map<String, Object>) launcher("collectorArgs"));
            checkFields((Map<?, ?>) expected.get("model_args"), SimPathsModel.class, model);
            checkFields((Map<?, ?>) expected.get("collector_args"), SimPathsCollector.class, collector);
            check("startYear", 2021, model.getStartYear());
            check("endYear", 2022, model.getEndYear());
            check("popSize", 2000, model.getPopSize());
            check("seed", 606L + i, model.getRandomSeedIfFixed());
            check("next", i < 2, runner.nextModel());
        }
        System.out.println("Verified UK model, collector and seeds 606-608 for " + args[0]);
    }
}
