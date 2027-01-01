/* (C) Copyright 2026, by Ross Richardson
 * Test the UK web input protections and desktop defaults.
 * @author ross richardson
 */
package simpaths.experiment;
import microsim.input.InputEditingPolicy;
import org.junit.jupiter.api.Test;
import simpaths.model.enums.Country;
import static org.junit.jupiter.api.Assertions.*;

class SimPathsInputEditingPolicyTest {
    @Test void onlyWebSessionsProtectPreparedInputsAcrossLifecycleStates() throws Exception {
        var field = SimPathsStart.class.getDeclaredField("webProfile");
        field.setAccessible(true);
        var previous = field.get(null);
        try {
            var builder = new SimPathsStart();
            field.set(null, null);
            assertNull(builder.inputReadOnlyReason("UKMOD/UKMODpolicySchedule.xlsx",
                    new InputEditingPolicy.State(false, false)));
            field.set(null, new SimPathsStartupConfig(Country.UK, 2021, 2026, 50000, 606L, true, null));
            for (boolean built : new boolean[]{false, true}) {
                for (boolean started : new boolean[]{false, true}) {
                    var state = new InputEditingPolicy.State(built, started);
                    for (String file : new String[]{"UKMOD/UKMODpolicySchedule.xlsx",
                            "UKMOD/UKMODoutput/training/UKMODpolicySchedule.xlsx",
                            "InitialPopulations/population_initial_UK_2021.csv", SimPathsUserDataStartup.ECONOMIC}) {
                        assertNotNull(builder.inputReadOnlyReason(file, state), file);
                    }
                    assertNull(builder.inputReadOnlyReason("other.xlsx", state));
                }
            }
        } finally {
            field.set(null, previous);
        }
    }
}
