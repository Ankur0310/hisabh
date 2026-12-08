package in.hisabh.phone;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.provider.Settings;
import android.provider.Telephony;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Bank SMS, read on this phone only. The engine (Python) asks for them; nothing here sends anything anywhere.
 * Only messages from senders with letters in their name (banks send as "AD-HDFCBK", people as phone numbers)
 * are handed over, and the engine keeps only completed bank payments from those.
 */
public final class SmsReader {

    private static final int ASK = 4701;
    private static Activity activity;

    private SmsReader() {}

    static void init(Activity a) {
        activity = a;
    }

    public static boolean hasPermission() {
        return activity != null
            && ContextCompat.checkSelfPermission(activity, Manifest.permission.READ_SMS) == PackageManager.PERMISSION_GRANTED;
    }

    /** Android's own "Allow hisabh to view SMS messages?" question. */
    public static void ask() {
        if (activity == null) {
            return;
        }
        activity.runOnUiThread(() ->
            ActivityCompat.requestPermissions(activity, new String[] { Manifest.permission.READ_SMS }, ASK)
        );
    }

    /** After "Don't allow" twice Android stops asking: the switch is then in the app's settings. */
    public static void openSettings() {
        if (activity == null) {
            return;
        }
        Intent i = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + activity.getPackageName()));
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        activity.startActivity(i);
    }

    /** Messages received after sinceMs (newest first, at most limit), as JSON [{sender, body, at}]. */
    public static String read(long sinceMs, int limit) throws Exception {
        JSONArray out = new JSONArray();
        if (!hasPermission()) {
            return out.toString();
        }
        String[] cols = { Telephony.Sms.ADDRESS, Telephony.Sms.BODY, Telephony.Sms.DATE };
        try (
            Cursor c = activity.getContentResolver().query(
                Telephony.Sms.Inbox.CONTENT_URI,
                cols,
                Telephony.Sms.DATE + " > ?",
                new String[] { String.valueOf(sinceMs) },
                Telephony.Sms.DATE + " DESC" // newest first: if there are more than limit, the old ones wait
            )
        ) {
            if (c == null) {
                return out.toString();
            }
            while (c.moveToNext() && out.length() < limit) {
                String sender = c.getString(0);
                if (sender == null || !sender.matches(".*[A-Za-z].*")) {
                    continue; // a person's number, not a bank
                }
                JSONObject m = new JSONObject();
                m.put("sender", sender);
                m.put("body", c.getString(1) == null ? "" : c.getString(1));
                m.put("at", c.getLong(2));
                out.put(m);
            }
        }
        return out.toString();
    }
}
