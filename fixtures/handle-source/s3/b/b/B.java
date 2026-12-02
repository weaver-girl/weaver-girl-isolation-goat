package b;

import com.github.cc11001100.weavergirl.api.plugin.AbstractPlugin;
import com.github.cc11001100.weavergirl.api.registry.InterceptorRegistry;

public class B extends AbstractPlugin {
  @Override
  public String name() {
    return "x-b";
  }

  @Override
  public void init(com.github.cc11001100.weavergirl.api.plugin.PluginContext c) {
    // Load the vendored copy AFTER startup so the transformer has a chance to weave it.
    Thread t =
        new Thread(
            () -> {
              try {
                Thread.sleep(1200);
              } catch (InterruptedException e) {
                return;
              }
              System.out.println(
                  "[x-b] private uses "
                      + new twin.Twin().impl()
                      + " loader="
                      + twin.Twin.class.getClassLoader());
            },
            "x-b");
    t.setDaemon(true);
    t.start();
  }

  @Override
  public void registerInterceptors(InterceptorRegistry r) {
    r.register(intercept("twin.Twin").method("value").before(inv -> {}).build());
  }
}
