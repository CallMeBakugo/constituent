package org.constituent.mobile;

import android.app.*;
import android.content.*;
import android.os.*;
import android.security.keystore.*;
import android.view.WindowManager;
import java.nio.ByteBuffer;
import java.security.*;
import java.util.Arrays;
import java.util.UUID;
import java.util.concurrent.*;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;

public final class Privacy implements Application.ActivityLifecycleCallbacks {
    private static Application app;
    private static final Handler main = new Handler(Looper.getMainLooper());
    static volatile CompletableFuture<Boolean> confirmation;
    private static native void screenOff();
    private static String lastClip;

    static void install(Application owner) {
        app = owner;
        System.loadLibrary("constituentbridge");
        owner.registerActivityLifecycleCallbacks(new Privacy());
        owner.registerReceiver(new BroadcastReceiver() {
            public void onReceive(Context context, Intent intent) { screenOff(); }
        }, new IntentFilter(Intent.ACTION_SCREEN_OFF));
    }
    public void onActivityCreated(Activity a, Bundle state) {
        a.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
    }
    public void onActivityResumed(Activity a) { main.postDelayed(Privacy::clearExpiredClipboard, 250); }
    public void onActivityStarted(Activity a) {}
    public void onActivityPaused(Activity a) {}
    public void onActivityStopped(Activity a) {}
    public void onActivityDestroyed(Activity a) {}
    public void onActivitySaveInstanceState(Activity a, Bundle state) {}

    static KeyguardManager guard() { return app.getSystemService(KeyguardManager.class); }

    private static void authenticate() throws Exception {
        if (!guard().isDeviceSecure()) throw new GeneralSecurityException();
        CompletableFuture<Boolean> future = new CompletableFuture<>();
        synchronized (Privacy.class) {
            if (confirmation != null) throw new GeneralSecurityException();
            confirmation = future;
        }
        try {
            app.startActivity(new Intent(app, CredentialActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            if (!future.get(90, TimeUnit.SECONDS)) throw new GeneralSecurityException();
        } finally { confirmation = null; }
    }

    private static byte[] protect(String mode, boolean seal, byte[] input) throws Exception {
        if (guard().isDeviceLocked() || !guard().isDeviceSecure()) throw new GeneralSecurityException();
        if (mode.equals("device")) authenticate();
        String alias = "Constituent.v3." + mode;
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (!store.containsAlias(alias) && seal) {
            KeyGenerator generator = KeyGenerator.getInstance("AES", "AndroidKeyStore");
            KeyGenParameterSpec.Builder spec = new KeyGenParameterSpec.Builder(alias,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256).setUnlockedDeviceRequired(true);
            if (mode.equals("device")) {
                spec.setUserAuthenticationRequired(true);
                if (Build.VERSION.SDK_INT >= 30) spec.setUserAuthenticationParameters(30, KeyProperties.AUTH_DEVICE_CREDENTIAL);
                else spec.setUserAuthenticationValidityDurationSeconds(30);
            }
            generator.init(spec.build());
            generator.generateKey();
        }
        SecretKey key = (SecretKey)store.getKey(alias, null);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        if (seal) {
            cipher.init(Cipher.ENCRYPT_MODE, key);
            byte[] data = cipher.doFinal(input);
            return ByteBuffer.allocate(12 + data.length).put(cipher.getIV()).put(data).array();
        }
        cipher.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(128, input, 0, 12));
        return cipher.doFinal(input, 12, input.length - 12);
    }

    private static long expires;
    private static void clearExpiredClipboard() {
        if (lastClip == null || SystemClock.elapsedRealtime() < expires) return;
        ClipboardManager cm = app.getSystemService(ClipboardManager.class);
        try {
            ClipDescription desc = cm.getPrimaryClipDescription();
            if (desc == null) return; // Access may resume when our window regains focus.
            if (lastClip.contentEquals(desc.getLabel() == null ? "" : desc.getLabel())) cm.clearPrimaryClip();
            lastClip = null;
        } catch (SecurityException ignored) {}
    }
    private static void copy(byte[] bytes) {
        String text = new String(bytes, java.nio.charset.StandardCharsets.UTF_8);
        main.post(() -> {
            String token = UUID.randomUUID().toString();
            ClipData clip = ClipData.newPlainText(token, text);
            PersistableBundle flags = new PersistableBundle();
            flags.putBoolean("android.content.extra.IS_SENSITIVE", true);
            clip.getDescription().setExtras(flags);
            app.getSystemService(ClipboardManager.class).setPrimaryClip(clip);
            lastClip = token;
            expires = SystemClock.elapsedRealtime() + 60000;
            main.postDelayed(Privacy::clearExpiredClipboard, 60000);
        });
    }

    public static byte[] request(String op, byte[] data) throws Exception {
        if (op.equals("locked")) return new byte[] {(byte)(guard().isDeviceLocked() ? 1 : 0)};
        if (op.equals("copy")) { copy(data); return new byte[0]; }
        String[] parts = op.split("/");
        if (parts.length != 2 || !Arrays.asList("device", "pin", "session").contains(parts[1]))
            throw new GeneralSecurityException();
        return protect(parts[1], parts[0].equals("seal"), data);
    }
}
