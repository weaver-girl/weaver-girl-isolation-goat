package p1;

import com.github.cc11001100.weavergirl.api.plugin.AbstractPlugin;
import com.github.cc11001100.weavergirl.api.registry.InterceptorRegistry;

public class P extends AbstractPlugin {
  @Override
  public String name() {
    return "clash-b";
  }

  @Override
  public void registerInterceptors(InterceptorRegistry r) {
    r.register(
        intercept("app.Target")
            .method("ping")
            .before(inv -> System.out.println("[clash-b] Marker=" + clash.Marker.who()))
            .build());
  }
}
