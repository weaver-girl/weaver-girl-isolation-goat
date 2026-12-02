package x;

import com.github.cc11001100.weavergirl.api.plugin.AbstractPlugin;

public class P extends AbstractPlugin {
  @Override
  public String name() {
    return "needs-rogue";
  }

  @Override
  public void init(com.github.cc11001100.weavergirl.api.plugin.PluginContext c) {
    // Reachable only if the dependency is on the plugin's class path.
    System.out.println(rogue.Dep.class.getName());
  }
}
