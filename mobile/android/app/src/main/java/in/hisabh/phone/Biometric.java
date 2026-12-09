package in.hisabh.phone;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyPermanentlyInvalidatedException;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import androidx.annotation.NonNull;
import androidx.biometric.BiometricManager;
import androidx.biometric.BiometricPrompt;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.FragmentActivity;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * Unlock with your fingerprint (or face) instead of typing the PIN.
 *
 * Your PIN is kept on this phone encrypted with a key inside Android's secure hardware (the Keystore). That key
 * works only right after you touch the sensor, and Android throws it away if someone adds a new fingerprint, so
 * the PIN can't be read without your finger. The engine (Python) asks; nothing here leaves the phone.
 *
 * enroll() and unlock() wait for your touch, so the engine calls them from its own thread, never Android's.
 */
public final class Biometric {

    private static final String KEY = "hisabh_pin_key";
    private static final String PREFS = "hisabh_biometric";
    private static final int STRONG = BiometricManager.Authenticators.BIOMETRIC_STRONG;
    private static FragmentActivity activity;

    private Biometric() {}

    static void init(FragmentActivity a) {
        activity = a;
    }

    /** "ok", or why not: "no_hardware", "none_enrolled" (no fingerprint set up in Android), "unavailable". */
    public static String status() {
        if (activity == null) {
            return "unavailable";
        }
        int s = BiometricManager.from(activity).canAuthenticate(STRONG);
        if (s == BiometricManager.BIOMETRIC_SUCCESS) {
            return "ok";
        }
        if (s == BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED) {
            return "none_enrolled";
        }
        if (s == BiometricManager.BIOMETRIC_ERROR_NO_HARDWARE) {
            return "no_hardware";
        }
        return "unavailable";
    }

    public static boolean isEnrolled() {
        return activity != null && prefs().contains("pin");
    }

    public static void forget() {
        if (activity == null) {
            return;
        }
        prefs().edit().clear().apply();
        try {
            KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
            ks.load(null);
            ks.deleteEntry(KEY);
        } catch (Exception ignored) {
            // nothing to remove
        }
    }

    /** Ask for a touch, then keep `pin` encrypted with the fingerprint-only key. "" if done, else what went wrong. */
    public static String enroll(String pin) {
        try {
            forget();
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE, newKey());
            Result r = ask(c, "Turn on fingerprint unlock", "Touch the sensor to use it for hisabh");
            if (r.error != null) {
                return r.error;
            }
            byte[] secret = r.cipher.doFinal(pin.getBytes(StandardCharsets.UTF_8));
            prefs()
                .edit()
                .putString("iv", Base64.encodeToString(r.cipher.getIV(), Base64.NO_WRAP))
                .putString("pin", Base64.encodeToString(secret, Base64.NO_WRAP))
                .apply();
            return "";
        } catch (Exception e) {
            forget();
            return "Couldn't turn it on: " + e.getMessage();
        }
    }

    /** Ask for a touch and give back the PIN. Throws with what to tell you if it can't. */
    public static String unlock() throws Exception {
        if (!isEnrolled()) {
            throw new Exception("Fingerprint unlock isn't on.");
        }
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
        try {
            byte[] iv = Base64.decode(prefs().getString("iv", ""), Base64.NO_WRAP);
            c.init(Cipher.DECRYPT_MODE, existingKey(), new GCMParameterSpec(128, iv));
        } catch (KeyPermanentlyInvalidatedException e) {
            forget(); // a fingerprint was added or removed in Android: the key is gone, by design
            throw new Exception("Fingerprints changed on this phone. Unlock with your PIN and turn fingerprint unlock on again.");
        }
        Result r = ask(c, "Unlock hisabh", "Touch the sensor");
        if (r.error != null) {
            throw new Exception(r.error);
        }
        byte[] pin = r.cipher.doFinal(Base64.decode(prefs().getString("pin", ""), Base64.NO_WRAP));
        return new String(pin, StandardCharsets.UTF_8);
    }

    // ------------------------------------------------------------------ inside

    private static SharedPreferences prefs() {
        return activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private static SecretKey newKey() throws Exception {
        KeyGenParameterSpec.Builder b = new KeyGenParameterSpec.Builder(
            KEY,
            KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setUserAuthenticationRequired(true)
            .setInvalidatedByBiometricEnrollment(true);
        if (Build.VERSION.SDK_INT >= 30) {
            b.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG);
        }
        KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        g.init(b.build());
        return g.generateKey();
    }

    private static SecretKey existingKey() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        return (SecretKey) ks.getKey(KEY, null);
    }

    private static final class Result {

        Cipher cipher;
        String error;
    }

    /** Show Android's fingerprint sheet and wait (up to a minute) for the touch. */
    private static Result ask(Cipher cipher, String title, String subtitle) throws InterruptedException {
        Result out = new Result();
        CountDownLatch done = new CountDownLatch(1);
        activity.runOnUiThread(() -> {
            BiometricPrompt prompt = new BiometricPrompt(
                activity,
                ContextCompat.getMainExecutor(activity),
                new BiometricPrompt.AuthenticationCallback() {
                    @Override
                    public void onAuthenticationSucceeded(@NonNull BiometricPrompt.AuthenticationResult result) {
                        BiometricPrompt.CryptoObject co = result.getCryptoObject();
                        out.cipher = co != null ? co.getCipher() : null;
                        if (out.cipher == null) {
                            out.error = "The fingerprint key didn't open.";
                        }
                        done.countDown();
                    }

                    @Override
                    public void onAuthenticationError(int code, @NonNull CharSequence message) {
                        out.error = message.toString();
                        done.countDown();
                    }
                }
            );
            BiometricPrompt.PromptInfo info = new BiometricPrompt.PromptInfo.Builder()
                .setTitle(title)
                .setSubtitle(subtitle)
                .setNegativeButtonText("Use PIN")
                .setAllowedAuthenticators(STRONG)
                .build();
            prompt.authenticate(info, new BiometricPrompt.CryptoObject(cipher));
        });
        if (!done.await(60, TimeUnit.SECONDS)) {
            out.error = "No touch in time.";
        }
        return out;
    }
}
