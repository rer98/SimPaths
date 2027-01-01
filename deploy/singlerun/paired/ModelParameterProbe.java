/* (C) Copyright 2026, by Ross Richardson
 * Check the UK desktop controller in the packaged SingleRun JAR.
 * Uses the desktop controller and a test clock, without preparing data or running the model.
 * @author ross richardson
 */
import java.awt.Component;
import java.awt.Container;
import java.nio.file.*;
import java.util.*;
import javax.swing.*;
import microsim.annotation.GUIparameter;
import microsim.data.GUIParameterHistory;
import microsim.data.db.Experiment;
import microsim.engine.SimulationEngine;
import microsim.event.SystemEventType;
import microsim.gui.shell.MicrosimShell;
import microsim.gui.shell.parameter.ParameterFrame;
import org.metawidget.swing.SwingMetawidget;
import org.objenesis.ObjenesisStd;
import simpaths.model.SimPathsModel;
import simpaths.model.enums.Country;

public class ModelParameterProbe {
    static class Clock extends SimulationEngine {
        Experiment run;
        public Experiment getCurrentExperiment() {return run;}
        public double getTime() {return 3.25;}
    }
    static Map<String,String> values(SimPathsModel model) throws Exception {
        var map=new LinkedHashMap<String,String>();
        for(var field: SimPathsModel.class.getDeclaredFields()) {
            if (!field.isAnnotationPresent(GUIparameter.class)) continue;
            field.setAccessible(true);
            map.put(field.getName(),String.valueOf(field.get(model)));
        }
        return map;
    }
    static Set<String> diff(Map<String,String> a, Map<String,String> b) {
        var change=new LinkedHashSet<String>();
        for(String key:a.keySet()) if(!Objects.equals(a.get(key),b.get(key))) change.add(key);
        return change;
    }
    static void widgets(Container parent,List<SwingMetawidget> ws) {
        for (Component child:parent.getComponents()) {
            if(child instanceof SwingMetawidget w) ws.add(w);
            else if(child instanceof Container c) widgets(c,ws);
        }
    }
    static void edit(List<SwingMetawidget> ws, String name, int value) {
        for(var w:ws) {
            if(w.getComponent(name) instanceof JSpinner spinner) {
                if(!spinner.isEnabled()) throw new AssertionError("disabled");
                spinner.setValue(value);return;
            }
            if(w.getComponent(name) instanceof JTextField text) {
                if(!text.isEditable() || !text.isEnabled()) throw new AssertionError("disabled");
                text.setText(Integer.toString(value));return;
            }
        }
        throw new AssertionError("Missing control " + name);
    }
    static void check(Path out) throws Exception {
        var owner=new ObjenesisStd().newInstance(MicrosimShell.class);
        var ctl=owner.new SimulationController(owner);
        var field=MicrosimShell.class.getDeclaredField("controller");
        field.setAccessible(true);
        field.set(owner,ctl);
        MicrosimShell.currentShell=owner;
        owner.getJDesktopPane().setSize(1440,900);
        var engine=new Clock();
        var model=new SimPathsModel(Country.UK,2021);
        var original=values(model);
        if(original.size()!=26 || !original.get("inflation").equals("111.6")) throw new AssertionError(original);
        engine.addSimulationManager(model);
        ctl.attachToSimEngine(engine);
        ctl.onEngineEvent(SystemEventType.Setup);
        List<Object> frames=new ArrayList<>(List.of(owner.getJDesktopPane().getAllFrames()));
        if (frames.isEmpty()) frames.addAll((List<?>) microsim.gui.GuiUtils.class.getMethod("getPlotterRegistry").invoke(null));
        if(frames.size()!=1) throw new AssertionError(frames.size());
        var frame=(ParameterFrame)frames.getFirst();
        try {
            var ws=new ArrayList<SwingMetawidget>();
            widgets(frame,ws);
            ctl.onEngineEvent(SystemEventType.Build);
            if (!original.equals(values(model))) throw new AssertionError("Initial Save changed parameters");
            engine.run = new Experiment();
            engine.run.setOutputFolder(out.toAbsolutePath().toString());
            GUIParameterHistory.writeInitial(out.toFile(), 0, model);
            Path csv = out.resolve("GUIparameters.csv");
            var initial = Files.readAllLines(csv);
            if (initial.size() != original.size() + 1) throw new AssertionError("Initial history");

            edit(ws, "endYear", 2027);
            ctl.updateModelParams();
            var saved = values(model);
            var rows = Files.readAllLines(csv);
            if (model.getEndYear() != 2027 || !diff(original, saved).equals(Set.of("endYear"))
                    || rows.size() != initial.size() + 1
                    || !rows.subList(0, initial.size()).equals(initial)
                    || !rows.getLast().equals("3.25,simpaths.model.SimPathsModel,endYear,2027")) {
                throw new AssertionError("Expected one end-year edit");
            }
            ctl.updateModelParams();
            if (!rows.equals(Files.readAllLines(csv)) || !saved.equals(values(model))) {
                throw new AssertionError("Repeated Save changed values or history");
            }
            System.out.println("PASS desktop Save recorded the end year once");

            // Observe the immediate listener separately. Improved recording is allowed.
            edit(ws, "startYear", 2022);
            System.out.println("Changed before Save " + diff(saved, values(model)));
            ctl.updateModelParams();
            System.out.println("Start-year history rows " + (Files.readAllLines(csv).size() - rows.size()));
        } finally {frame.dispose();}
    }
    public static void main(String[] args)throws Exception {
        SwingUtilities.invokeAndWait(()->{
            try {check(Path.of(args[0]));} catch(Exception e){throw new RuntimeException(e);}
        });
    }
}
