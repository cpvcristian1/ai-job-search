package com.autojob.app;

import android.content.Intent;
import android.os.Bundle;
import android.webkit.WebSettings;
import android.webkit.WebView;
import com.getcapacitor.BridgeActivity;
import org.json.JSONObject;

/**
 * Main Capacitor entry activity for AutoJob.
 * Forwards Android ACTION_SEND text shares (e.g. LinkedIn job links) into the
 * WebView via the `autojob:share` CustomEvent without external plugin deps.
 */
public class MainActivity extends BridgeActivity {
    private String pendingSharedText = null;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (bridge != null && bridge.getWebView() != null) {
            // Allow USB adb-reverse http://127.0.0.1:8931 requests from Capacitor https://localhost
            bridge.getWebView().getSettings().setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        }
        captureShareIntent(getIntent());
        if (pendingSharedText != null) {
            dispatchSharedTextWhenReady(pendingSharedText, 450);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        captureShareIntent(intent);
        if (pendingSharedText != null) {
            dispatchSharedTextWhenReady(pendingSharedText, 120);
        }
    }

    private void captureShareIntent(Intent intent) {
        if (intent == null) {
            return;
        }
        String action = intent.getAction();
        String type = intent.getType();
        if (Intent.ACTION_SEND.equals(action) && type != null && type.startsWith("text/")) {
            String text = intent.getStringExtra(Intent.EXTRA_TEXT);
            if (text != null && !text.trim().isEmpty()) {
                pendingSharedText = text.trim();
            }
        }
    }

    private void dispatchSharedTextWhenReady(final String text, long delayMs) {
        if (bridge == null || bridge.getWebView() == null) {
            return;
        }
        final WebView webView = bridge.getWebView();
        final String quoted = JSONObject.quote(text);
        final String js = "window.dispatchEvent(new CustomEvent('autojob:share', { detail: { text: " + quoted + " } }));";
        webView.postDelayed(() -> {
            webView.evaluateJavascript(js, null);
            pendingSharedText = null;
        }, delayMs);
    }
}
