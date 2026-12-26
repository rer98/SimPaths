/* (C) Copyright 2026, by Ross Richardson
 * Bind a prepared UK donor database and CSV to the exact inputs used by the isolated worker.
 * @author ross richardson
 */
package simpaths.experiment;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import static simpaths.experiment.SimPathsPreparedDefaults.hash;

record SimPathsPreparedDonors(SimPathsPreparedPopulation population, List<List<String>> schedule,
        Map<String,String> inputs, String csvHash, SimPathsPreparedDefaults lookup, Map<Integer,Double> inflation) {
    private static final String CSV = "tax_donor_population_UK.csv";

    private static Set<String> dependencies(List<List<String>> schedule) {
        var names = new TreeSet<>(Set.of(SimPathsUserDataStartup.ECONOMIC));
        for (var row : schedule) names.add("UKMOD/UKMODoutput/" + row.getFirst());
        return names;
    }

    static SimPathsPreparedDonors installed(Path input, int year, List<List<String>> rows,
            SimPathsPreparedDefaults lookup) throws IOException {
        return new SimPathsPreparedDonors(SimPathsPreparedPopulation.installed(input, year), rows,
                SimPathsPreparedDefaults.hashes(input, dependencies(rows)), hash(input.resolve(CSV)),
                lookup == null ? null : lookup.lookupOnly(),
                SimPathsDonorInflation.read(input.resolve(SimPathsUserDataStartup.ECONOMIC), rows));
    }

    enum Reuse { NONE, SURVEY, DONORS, BOTH, RECALCULATE }

    // Compare the effective inputs in the private candidate after applying all upload choices.
    Reuse stage(Path candidate, int year, List<List<String>> rows, long copyBudget) throws IOException {
        if (!rows.equals(schedule) || csvHash == null || population.surveyHash() == null) return Reuse.NONE;
        String economic = SimPathsUserDataStartup.ECONOMIC;
        if (inputs.get(economic) == null) return Reuse.NONE;
        boolean sameSurvey = year == population.year() && population.surveyHash().equals(
                hash(candidate.resolve(SimPathsPreparedPopulation.survey(year))));
        boolean sameEconomics = inputs.get(economic).equals(hash(candidate.resolve(economic)));
        for (String name : dependencies(rows))
            if (!name.equals(economic) && !hash(candidate.resolve(name)).equals(inputs.get(name))) return Reuse.NONE;
        Reuse reuse;
        if (sameEconomics || SimPathsDonorInflation.matches(inflation, candidate.resolve(economic), rows)) {
            reuse = sameSurvey ? Reuse.BOTH : Reuse.DONORS;
        } else if (sameSurvey) {
            // The model looks policies up by system year. Avoid ambiguous lookups.
            var years = new HashSet<Integer>();
            for (var row : rows) if (!years.add(Integer.parseInt(row.get(2)))) return Reuse.NONE;
            reuse = Reuse.RECALCULATE;
        } else {
            return Reuse.NONE;
        }
        return copyVerified(candidate, copyBudget) ? reuse : Reuse.NONE;
    }

    private boolean copyVerified(Path candidate, long copyBudget) throws IOException {
        var csv = population.database().resolveSibling(CSV);
        var target = candidate.resolve(CSV);
        if (Files.exists(target, LinkOption.NOFOLLOW_LINKS)) throw new IOException("Expected a fresh donor candidate");
        boolean ready = false;
        try {
            // A generated CSV can exceed the worker's limit for a staged input.
            // In that case regenerate it normally instead of failing at worker startup.
            if (!Files.isRegularFile(csv, LinkOption.NOFOLLOW_LINKS)
                    || Files.size(csv) > Math.min(copyBudget, SimPathsWebInputBudget.TABULAR_BYTES)) return false;
            try (var in = Files.newInputStream(csv, LinkOption.NOFOLLOW_LINKS)) { Files.copy(in, target); }
            if (!csvHash.equals(hash(target))) return false;
            ready = population.copyDatabase(candidate, copyBudget - Files.size(target));
            return ready;
        } catch (IOException invalid) {
            if (SimPathsPreparationStorage.exhausted(invalid)) throw invalid;
            return false;
        } finally {
            if (!ready) Files.deleteIfExists(target);
        }
    }
}
