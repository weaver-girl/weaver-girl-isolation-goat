package twin;

public class Drive {
  public static void main(String[] a) throws Exception {
    System.out.println("APP twin=" + new Twin().impl() + " value=" + new Twin().value());
    Thread.sleep(1500);
  }
}
