package in.hisabh.phone;

import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import androidx.core.content.FileProvider;
import androidx.core.content.pm.PackageInfoCompat;
import java.io.File;

/**
 * App updates without reinstalling: the engine (Python) downloads a newer hisabh.apk into the app's private
 * folder and calls install(); Android's own installer then asks you to confirm. An update keeps your data,
 * PIN and pairing, as long as it is signed with the same key as the installed app.
 */
public final class Updater {

    private static Context ctx;

    private Updater() {}

    static void init(Context context) {
        ctx = context.getApplicationContext();
    }

    public static long versionCode() throws Exception {
        PackageInfo pi = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
        return PackageInfoCompat.getLongVersionCode(pi);
    }

    public static String versionName() throws Exception {
        return ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0).versionName;
    }

    /** Whether you have allowed hisabh to install updates (Android asks once). */
    public static boolean canInstall() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return true;
        }
        return ctx.getPackageManager().canRequestPackageInstalls();
    }

    /** Opens Android's "Install unknown apps" switch for hisabh. */
    public static void openInstallPermission() {
        Intent i = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + ctx.getPackageName()));
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        ctx.startActivity(i);
    }

    /** Hands the downloaded APK to Android's installer, which shows its own "Update" confirmation. */
    public static void install(String path) {
        File apk = new File(path);
        Uri uri = FileProvider.getUriForFile(ctx, ctx.getPackageName() + ".fileprovider", apk);
        Intent i = new Intent(Intent.ACTION_VIEW);
        i.setDataAndType(uri, "application/vnd.android.package-archive");
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        ctx.startActivity(i);
    }
}
