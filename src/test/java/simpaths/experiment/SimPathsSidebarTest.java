/* (C) Copyright 2026, by Ross Richardson
 * Check sidebar setup and parameter limits for the UK web profile and the desktop.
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
    @Test void userDataAcceptsVariablePopulationAndRequiresPreparedInputs() throws Exception {
        var field = SimPathsStart.class.getDeclaredField("webProfile");
        field.setAccessible(true);
        var previous = field.get(null);
        try (var startup = mockStatic(SimPathsUserDataStartup.class)) {
            var profile = new SimPathsStartupConfig(Country.UK, 2021, 2026, 50000, 606L, true, 111.6);
            field.set(null, profile);
            var builder = new SimPathsStart();
            // The cold parameter request constructs the model before it asks for constraints.
            builder.buildExperiment(mock(SimulationEngine.class));
            startup.verify(() -> SimPathsUserDataStartup.attach(any(simpaths.model.SimPathsModel.class)));
            assertEquals(profile.constraints(), builder.parameterConstraints());
            builder.validateWebBuildParameters(Map.of("popSize", 5000));
            startup.verify(SimPathsUserDataStartup::requireReady);
            assertThrows(IllegalArgumentException.class,
                    () -> builder.validateWebBuildParameters(Map.of("startYear", 2022)));
            assertThrows(IllegalArgumentException.class,
                    () -> builder.validateWebBuildParameters(Map.of("popSize", 50001)));
            startup.verifyNoMoreInteractions();
        } finally {
            field.set(null, previous);
        }
    }

    @Test void desktopHasNoWebConstraints() throws Exception {
        var field = SimPathsStart.class.getDeclaredField("webProfile");
        field.setAccessible(true);
        var previous = field.get(null);
        try {
            field.set(null, null);
            var builder = new SimPathsStart();
            assertTrue(builder.parameterConstraints().isEmpty());
            assertDoesNotThrow(() -> builder.validateWebBuildParameters(Map.of("popSize", 50001)));
        } finally {
            field.set(null, previous);
        }
    }
}
