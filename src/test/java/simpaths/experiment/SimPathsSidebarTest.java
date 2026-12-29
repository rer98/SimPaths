/* (C) Copyright 2026, by Ross Richardson
 * Check sidebar setup and parameter limits for user data and training profiles.
 * @author ross richardson
 */
package simpaths.experiment;

import java.util.Map;
import microsim.engine.SimulationEngine;
import org.junit.jupiter.api.Test;
import simpaths.model.enums.Country;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class SimPathsSidebarTest {
    @Test void userDataDoesNotConsultQuickStart() throws Exception {
        var field = SimPathsStart.class.getDeclaredField("webProfile");
        field.setAccessible(true);
        var previous = field.get(null);
        try (var quick = mockStatic(SimPathsQuickStart.class);
             var startup = mockStatic(SimPathsUserDataStartup.class)) {
            var profile = new SimPathsStartupConfig(Country.UK, 2021, 2026, 50000, 606L, true, false, 111.6);
            field.set(null, profile);
            var builder = new SimPathsStart();
            // The cold parameter request constructs the model before it asks for constraints.
            builder.buildExperiment(mock(SimulationEngine.class));
            assertEquals(profile.constraints(false), builder.parameterConstraints());
            builder.validateWebBuildParameters(Map.of("popSize", 5000));
            startup.verify(SimPathsUserDataStartup::requireReady);
            assertThrows(IllegalArgumentException.class,
                    () -> builder.validateWebBuildParameters(Map.of("startYear", 2022)));
            quick.verifyNoInteractions();
        } finally {
            field.set(null, previous);
        }
    }

    @Test void onlyPreparedTrainingUsesFixedPopulationRules() throws Exception {
        var field = SimPathsStart.class.getDeclaredField("webProfile");
        field.setAccessible(true);
        var previous = field.get(null);
        try (var quick = mockStatic(SimPathsQuickStart.class)) {
            var builder = new SimPathsStart();
            field.set(null, null);
            assertTrue(builder.parameterConstraints().isEmpty());
            var training = SimPathsStartupConfig.quickStart(20000);
            field.set(null, training);
            assertEquals(training.constraints(false), builder.parameterConstraints());
            quick.when(SimPathsQuickStart::isEnabled).thenReturn(true);
            assertEquals(training.constraints(true), builder.parameterConstraints());
        } finally {
            field.set(null, previous);
        }
    }
}
