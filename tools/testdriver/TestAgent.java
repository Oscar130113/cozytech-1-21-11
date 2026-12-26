import java.lang.instrument.Instrumentation;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;

public class TestAgent {
    static Method findMethod(Class<?> cls, String name, int paramCount) {
        for (Class<?> c = cls; c != null; c = c.getSuperclass()) {
            for (Method m : c.getDeclaredMethods()) {
                if (m.getName().equals(name) && m.getParameterCount() == paramCount) {
                    m.setAccessible(true);
                    return m;
                }
            }
        }
        throw new RuntimeException("Method not found: " + cls.getName() + "#" + name + "/" + paramCount);
    }

    static Method findExecutorMethod(Class<?> cls) {
        for (Class<?> c = cls; c != null; c = c.getSuperclass()) {
            for (Method m : c.getDeclaredMethods()) {
                if (m.getParameterCount() == 1 && m.getParameterTypes()[0] == Runnable.class
                        && (m.getName().equals("execute") || m.getName().equals("method_18869") || void.class == m.getReturnType() && m.getName().contains("execute"))) {
                    m.setAccessible(true);
                    return m;
                }
            }
        }
        for (Method m : cls.getMethods()) {
            if (m.getParameterCount() == 1 && m.getParameterTypes()[0] == Runnable.class) {
                m.setAccessible(true);
                return m;
            }
        }
        throw new RuntimeException("Executor.execute(Runnable) not found on " + cls);
    }

    static Field findField(Class<?> cls, String name) {
        for (Class<?> c = cls; c != null; c = c.getSuperclass()) {
            try {
                Field f = c.getDeclaredField(name);
                f.setAccessible(true);
                return f;
            } catch (NoSuchFieldException ignored) {}
        }
        throw new RuntimeException("Field not found: " + cls.getName() + "#" + name);
    }

    public static void premain(String args, Instrumentation inst) {
        Thread t = new Thread(() -> runDriver(inst), "TestDriver-Thread");
        t.setDaemon(true);
        t.start();
    }

    static void execRender(Method execM, Object mc, Runnable r) throws Exception {
        execM.invoke(mc, r);
    }

    static void runDriver(Instrumentation inst) {
        try {
            String worldName = System.getProperty("test.world", "CozyTestWorld");
            String cmdsCsv = System.getProperty("test.commands", "");
            long holdSec = Long.parseLong(System.getProperty("test.hold", "15"));
            long bootWaitSec = Long.parseLong(System.getProperty("test.menuWait", "10"));

            Class<?> mcCls = null;
            Object mc = null;
            long deadline = System.currentTimeMillis() + 150000;
            while (System.currentTimeMillis() < deadline) {
                if (mcCls == null) {
                    for (Class<?> c : inst.getAllLoadedClasses()) {
                        if ("net.minecraft.class_310".equals(c.getName())) {
                            mcCls = c;
                            break;
                        }
                    }
                }
                try {
                    if (mcCls != null) {
                        mc = findMethod(mcCls, "method_1551", 0).invoke(null);
                        if (mc != null) break;
                    }
                } catch (Throwable ignored) {}
                Thread.sleep(1000);
            }
            if (mc == null) {
                System.out.println("TEST_DRIVER_FAIL no MinecraftClient instance");
                System.exit(2);
            }
            final Object mcF = mc;
            final Class<?> mcClsF = mcCls;
            Method execM = findExecutorMethod(mcCls);
            System.out.println("TEST_DRIVER_CLIENT_READY execMethod=" + execM.getName() + " waiting " + bootWaitSec + "s");
            Thread.sleep(bootWaitSec * 1000L);

            final boolean[] startCalled = {false};
            final Throwable[] startErr = {null};
            execRender(execM, mcF, () -> {
                try {
                    Object loader = findMethod(mcClsF, "method_41735", 0).invoke(mcF);
                    try {
                        findMethod(loader.getClass(), "method_57784", 2).invoke(loader, worldName, (Runnable) () -> System.out.println("TEST_DRIVER_WORLD_ERROR_CALLBACK"));
                    } catch (Throwable t1) {
                        System.out.println("TEST_DRIVER_FALLBACK_SESSION_START cause=" + t1.getCause());
                        Object sess = findMethod(loader.getClass(), "method_41901", 1).invoke(loader, worldName);
                        findMethod(loader.getClass(), "method_57782", 2).invoke(loader, sess, (Runnable) () -> System.out.println("TEST_DRIVER_WORLD_ERROR_CALLBACK"));
                    }
                    startCalled[0] = true;
                    System.out.println("TEST_DRIVER_START_CALLED " + worldName);
                } catch (Throwable t) {
                    Throwable c = (t instanceof InvocationTargetException && t.getCause() != null) ? t.getCause() : t;
                    startErr[0] = c;
                    c.printStackTrace();
                }
            });

            Field playerField = findField(mcCls, "field_1724");
            Method getServer = findMethod(mcCls, "method_1576", 0);
            long wDeadline = System.currentTimeMillis() + 120000;
            boolean inWorld = false;
            long firstPlayerTime = 0;
            while (System.currentTimeMillis() < wDeadline) {
                if (startErr[0] != null) break;
                Object player = playerField.get(mcF);
                Object server = getServer.invoke(mcF);
                if (player != null && server != null) {
                    if (firstPlayerTime == 0) firstPlayerTime = System.currentTimeMillis();
                    if (System.currentTimeMillis() - firstPlayerTime > 5000) {
                        inWorld = true;
                        break;
                    }
                }
                Thread.sleep(1000);
            }
            if (!inWorld) {
                System.out.println("TEST_DRIVER_FAIL world not ready (startCalled=" + startCalled[0] + ", err=" + startErr[0] + ")");
                System.exit(3);
            }
            System.out.println("TEST_DRIVER_IN_WORLD " + worldName);

            String openWaypoints = System.getProperty("test.openWaypoints", "false");
            if ("true".equals(openWaypoints)) {
                Thread.sleep(3000);
                execRender(execM, mcF, () -> {
                    try {
                        Class<?> fnCls = Class.forName("xaero.hud.minimap.controls.key.function.WaypointMenuFunction",
                                true, mcClsF.getClassLoader());
                        java.lang.reflect.Constructor<?> ctor = fnCls.getDeclaredConstructor();
                        ctor.setAccessible(true);
                        Object fn = ctor.newInstance();
                        fnCls.getMethod("onPress").invoke(fn);
                        System.out.println("TEST_DRIVER_OPENED_WAYPOINTS_GUI");
                    } catch (Throwable t) {
                        Throwable c = (t instanceof InvocationTargetException && t.getCause() != null) ? t.getCause() : t;
                        c.printStackTrace();
                        System.out.println("TEST_DRIVER_WAYPOINTS_ERROR " + c);
                    }
                });
            }

            if (!cmdsCsv.isEmpty()) {
                for (String c : cmdsCsv.split("\\|")) {
                    final String cmd = c.trim();
                    if (!cmd.isEmpty()) {
                        Thread.sleep(2500);
                        execRender(execM, mcF, () -> {
                            try {
                                Object nh = findMethod(mcClsF, "method_1562", 0).invoke(mcF);
                                if (cmd.startsWith("/")) {
                                    findMethod(nh.getClass(), "method_45730", 1).invoke(nh, cmd.substring(1));
                                } else {
                                    findMethod(nh.getClass(), "method_45729", 1).invoke(nh, cmd);
                                }
                                System.out.println("TEST_DRIVER_CMD_SENT " + cmd);
                            } catch (Throwable t) {
                                t.printStackTrace();
                            }
                        });
                    }
                }
            }

            System.out.println("TEST_DRIVER_HOLDING " + holdSec + "s");
            Thread.sleep(holdSec * 1000L);
            System.out.println("TEST_DRIVER_HOLD_DONE scheduling graceful stop");
            execRender(execM, mcF, () -> {
                try {
                    findMethod(mcClsF, "method_1592", 0).invoke(mcF);
                } catch (Throwable t) {
                    t.printStackTrace();
                }
            });
            Thread.sleep(120000);
            System.out.println("TEST_DRIVER_FORCE_EXIT_AFTER_TIMEOUT");
            System.exit(0);
        } catch (Throwable t) {
            Throwable c = (t instanceof InvocationTargetException && t.getCause() != null) ? t.getCause() : t;
            c.printStackTrace();
            System.out.println("TEST_DRIVER_EXCEPTION " + c);
            System.exit(4);
        }
    }
}
