/* (C) Copyright 2026, by Ross Richardson
 * Verify that web builds register nested charts without a desktop shell.
 * @author ross richardson
 */
package simpaths.experiment;

import java.util.List;
import javax.swing.JInternalFrame;
import javax.swing.JTabbedPane;
import microsim.gui.GuiUtils;
import microsim.gui.plot.TimeSeriesSimulationPlotter;
import microsim.gui.shell.MicrosimShell;
import microsim.web.server.ChartResponseUtils;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class SimPathsObserverWebTest {
    @Test void registersEachBuildWithoutADesktop() {
        assertNull(MicrosimShell.currentShell);
        assertTrue(GuiUtils.getPlotterRegistry().isEmpty());
        boolean previous = GuiUtils.isWebMode();
        try {
            GuiUtils.setWebMode(true);
            for (int run = 1; run <= 2; run++) {
                var frame = new JInternalFrame("Charts");
                var tabs = new JTabbedPane();
                var plot = new TimeSeriesSimulationPlotter("Individuals by age", "");
                tabs.addTab("Age", plot);
                frame.add(tabs);
                SimPathsObserver.addChartsWindow(frame);
                assertEquals(List.of(frame), GuiUtils.getPlotterRegistry());
                assertEquals(List.of(plot), ChartResponseUtils.discoverPlotters(GuiUtils.getPlotterRegistry()));
                GuiUtils.clearRegistry();
                frame.dispose();
            }
        } finally {
            GuiUtils.clearRegistry();
            GuiUtils.setWebMode(previous);
        }
    }
}
