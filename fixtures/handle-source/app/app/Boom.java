package app;

public class Boom {
  public static void main(String[] a) { run(); }

  public static int run() {
    throw new IllegalStateException("boom");
  }
}
