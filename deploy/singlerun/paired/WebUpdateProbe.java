/* (C) Copyright 2026, by Ross Richardson
 * Exercise the SingleRun parameter update handler with an in-memory request and UK year constraints.
 * @author ross richardson
 */
package simpaths.experiment;

import java.lang.reflect.Proxy;
import java.util.*;
import java.nio.file.*;
import io.javalin.http.Context;
import microsim.annotation.GUIparameter;
import microsim.data.GUIParameterHistory;
import microsim.data.db.Experiment;
import microsim.engine.SimulationEngine;
import microsim.web.SimulationServer;
import microsim.web.server.ParameterIntrospection;
import simpaths.model.SimPathsModel;
import simpaths.model.enums.Country;

public class WebUpdateProbe {
    static void put(Class<?> cls, Object on, String name, Object value) throws Exception {
        var field=cls.getDeclaredField(name);
        field.setAccessible(true);
        field.set(on,value);
    }
    static void update(Map<String,Object> params, int expected) throws Exception {
        int[] status={200};
        Context ctx=(Context)Proxy.newProxyInstance(Context.class.getClassLoader(),new Class<?>[]{Context.class},
                (proxy,method,args)->switch(method.getName()) {
                    case "bodyAsClass" -> params;
                    case "status" -> {status[0]=(Integer)args[0]; yield proxy;}
                    case "json" -> {System.out.println("Request "+params+" status "+status[0]+" "+args[0]); yield proxy;}
                    default -> throw new AssertionError(method);
                });
        var handle=SimulationServer.class.getDeclaredMethod("handleUpdateParams",Context.class);
        handle.setAccessible(true);
        handle.invoke(null,ctx);
        if(status[0]!=expected)throw new AssertionError(params);
    }
    public static void main(String[] args)throws Exception {
        Path out=Files.createDirectories(Path.of(args[0]));
        var model=new SimPathsModel(Country.UK,2021);
        var engine=SimulationEngine.getInstance();
        var experiment=new Experiment();
        experiment.setOutputFolder(out.toAbsolutePath().toString());
        put(SimulationEngine.class,engine,"currentExperiment",experiment);
        engine.addSimulationManager(model);
        SimPathsStart.configureWeb(SimPathsStartupConfig.userData(2021));
        var builder=new SimPathsStart();
        engine.setExperimentBuilder(builder);
        put(SimulationServer.class,null,"engine",engine);
        put(SimulationServer.class,null,"model",model);
        List<Map<String,Object>> parameters=new ArrayList<>();
        ParameterIntrospection.extractParameters(model,parameters);
        ParameterIntrospection.addConstraints(parameters,builder.parameterConstraints());
        var groups=new LinkedHashMap<String,Integer>();
        for(var p:parameters) {
            var a=SimPathsModel.class.getDeclaredField((String)p.get("name")).getAnnotation(GUIparameter.class);
            groups.merge(a.section(),1,Integer::sum);
            if(p.get("name").equals("startYear"))System.out.println(p);
        }
        if (parameters.size() != 26 || parameters.stream().anyMatch(p -> !p.containsKey("section"))) {
            throw new AssertionError("Incomplete UK parameter metadata");
        }
        System.out.println("Groups " + groups);
        GUIParameterHistory.writeInitial(out.toFile(),0,model);
        var csv=out.resolve("GUIparameters.csv");
        var initial=Files.readAllLines(csv);
        var old=GUIParameterHistory.capture(model);
        update(Map.of("startYear",2022),400);
        if(!initial.equals(Files.readAllLines(csv)) || !old.equals(GUIParameterHistory.capture(model))) throw new AssertionError("Year changed");
        update(Map.of("endYear",2027),200);
        var saved = Files.readAllLines(csv);
        update(Map.of("endYear",2027),200);
        var lines=Files.readAllLines(csv);
        if (initial.size() != 27 || lines.size() != 28 || !lines.equals(saved)
                || !initial.equals(lines.subList(0, 27)) || !lines.getLast().endsWith(",endYear,2027")
                || model.getEndYear() != 2027) throw new AssertionError(lines);
        System.out.println("PASS rejected new start year, no changes to 26 fields, recorded endYear once");
    }
}
