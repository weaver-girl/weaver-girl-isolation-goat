package a;

import com.github.cc11001100.weavergirl.api.plugin.AbstractPlugin;
import com.github.cc11001100.weavergirl.api.registry.InterceptorRegistry;

public class A extends AbstractPlugin {
  @Override
  public String name() {
    return "x-a";
  }

  @Override
  public void registerInterceptors(InterceptorRegistry r) {
    r.register(
        intercept("twin.Twin")
            .anyMethod()
            .before(
                inv ->
                    System.out.println(
                        "[x-a] FIRED loader="
                            + inv.getTargetClass().getClassLoader()
                            + " method="
                            + inv.getMethodName()))
            .build());
  }
}
