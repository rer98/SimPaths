package simpaths.experiment;

import microsim.parameter.ParameterConstraints;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import simpaths.model.SimPathsModel;
import simpaths.model.enums.Country;

/* (C) Copyright 2026, by Ross Richardson
 *
 * UK SingleRun defaults and constraints for uploaded and bundled data.
 *
 * @author ross richardson
 *
 */
public record SimPathsStartupConfig(Country country, int startYear, int endYear,
        int populationSize, long seed, boolean includeObserver, Double preparedInflation) {
    public static SimPathsStartupConfig userData(int year) {
        return userData(year, List.of());
    }
    static SimPathsStartupConfig userData(int year, List<List<String>> schedule) {
        // Build applies sidebar values after loading the workbook. Preserve the
        // installed start-year index when the prepared donors depend on it.
        var model = new SimPathsModel(Country.UK, year);
        return new SimPathsStartupConfig(Country.UK, year, Math.max(year, model.getEndYear()),
                model.getPopSize(), model.getRandomSeedIfFixed(), true,
                !schedule.isEmpty() && year <= SimPathsDonorInflation.through(schedule) ? model.getInflation() : null);
    }
    public SimPathsStartupConfig {
        if (country != Country.UK || endYear < startYear || populationSize <= 0) {
            throw new IllegalArgumentException("Unsupported UK startup configuration");
        }
    }

    public Map<String, ParameterConstraints.Rule> constraints() {
        var rules = new LinkedHashMap<String, ParameterConstraints.Rule>();
        rules.put("country", ParameterConstraints.Rule.required("UK", "This deployment supports UK"));
        rules.put("startYear", ParameterConstraints.Rule.integerRange(startYear, startYear, "Start year is selected during startup"));
        rules.put("endYear", new ParameterConstraints.Rule(Integer.toString(startYear), null, null, true, "End year must not precede start year"));
        rules.put("popSize", ParameterConstraints.Rule.integerRange(1, 50000, "This deployment supports target populations up to 50000"));
        if (preparedInflation != null) {
            String index = preparedInflation.toString();
            rules.put("inflation", new ParameterConstraints.Rule(index, index, null, false,
                    "The starting inflation index is fixed by donor preparation. To change it, supply economic_time_series.xlsx at startup."));
        }
        return Map.copyOf(rules);
    }

    public void validateBuildParameters(Map<String, Object> parameters) {
        ParameterConstraints.validate(constraints(), parameters);
    }
}
