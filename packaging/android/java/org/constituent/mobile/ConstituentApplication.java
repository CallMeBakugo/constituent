package org.constituent.mobile;

import android.util.Base64;
import android.util.Log;

import org.qtproject.qt.android.bindings.QtApplication;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.security.cert.X509Certificate;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

public class ConstituentApplication extends QtApplication {
    @Override
    public void onCreate() {
        super.onCreate();
        Privacy.install(this);
        // Android and the bundled OpenSSL use different certificate-directory hashes.
        // Ask Android which issuers this app trusts each time the process starts.
        File anchors = new File(getFilesDir(), "android-trust.pem");
        try (FileOutputStream output = new FileOutputStream(anchors)) {
            TrustManagerFactory factory = TrustManagerFactory.getInstance(
                    TrustManagerFactory.getDefaultAlgorithm());
            factory.init((KeyStore) null);
            for (TrustManager manager : factory.getTrustManagers()) {
                if (manager instanceof X509TrustManager) {
                    for (X509Certificate cert : ((X509TrustManager) manager).getAcceptedIssuers()) {
                        output.write("-----BEGIN CERTIFICATE-----\n".getBytes(StandardCharsets.US_ASCII));
                        output.write(Base64.encode(cert.getEncoded(), Base64.DEFAULT));
                        output.write("-----END CERTIFICATE-----\n".getBytes(StandardCharsets.US_ASCII));
                    }
                }
            }
        } catch (GeneralSecurityException | IOException error) {
            if (!anchors.delete() && anchors.exists()) {
                Log.w("Constituent", "Could not remove the incomplete trust bundle");
            }
            Log.w("Constituent", "Could not read Android's trusted certificates", error);
        }
    }
}
