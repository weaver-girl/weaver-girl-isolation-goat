package app;

public class Drive2 {
  public static void main(String[] a) throws Exception {
    System.out.println("APP twin=" + new twin.Twin().impl() + " value=" + new twin.Twin().value());
    Thread.sleep(1500);
    new twin.Twin().value();
  }
}
