package org.constituent.mobile;
import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

public final class CredentialActivity extends Activity {
    public void onCreate(Bundle state) {
        super.onCreate(state);
        if (Privacy.confirmation == null) { finish(); return; }
        if (state == null) {
            Intent intent = Privacy.guard().createConfirmDeviceCredentialIntent("Unlock Constituent", "Confirm your device credential");
            if (intent == null) { finish(); return; }
            startActivityForResult(intent, 1);
        }
    }
    protected void onActivityResult(int req, int result, Intent data) {
        super.onActivityResult(req,result,data);
        if (req == 1 && Privacy.confirmation != null) Privacy.confirmation.complete(result == RESULT_OK);
        finish();
    }
}
