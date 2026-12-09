package in.hisabh.phone;

import android.os.Bundle;
import android.util.Log;
import androidx.activity.EdgeToEdge;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import com.getcapacitor.BridgeActivity;

/**
 * Starts the hisabh engine (Python, the same code as on the laptop) on 127.0.0.1 inside the app, then shows it.
 * The start screen (www/index.html) waits until the engine answers and then opens it.
 */
public class MainActivity extends BridgeActivity {

    static final int PORT = 8765;
    private static boolean started = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        Updater.init(this);
        SmsReader.init(this);
        Biometric.init(this);
        startEngine();
    }

    private synchronized void startEngine() {
        if (started) {
            return;
        }
        started = true;
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(getApplicationContext()));
        }
        Thread t = new Thread(() -> {
            try {
                Python.getInstance().getModule("pfos.phone").callAttr("start", PORT);
            } catch (Throwable e) {
                Log.e("hisabh", "The engine stopped", e);
                started = false;
            }
        }, "hisabh-engine");
        t.setDaemon(true);
        t.start();
    }
}
