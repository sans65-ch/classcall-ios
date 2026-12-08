package com.classcall.sender;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.DhcpInfo;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Bundle;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.text.TextUtils;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.ArrayAdapter;
import android.widget.AutoCompleteTextView;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.HttpURLConnection;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URL;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;

public class MainActivity extends Activity {

    private static final int DISCOVERY_PORT = 45678;
    private static final int DEFAULT_TCP_PORT = 45679;
    private static final String PREFS = "classcall";
    private static final String RELAY_BASE = "https://ntfy.sh/";

    private static final int COLOR_OK = 0xFF15803D;
    private static final int COLOR_ERR = 0xFFDC2626;
    private static final int COLOR_MUTED = 0xFF64748B;

    private AutoCompleteTextView callName;
    private EditText callPurpose;
    private EditText roomInput;
    private Button callBtn;
    private TextView callStatus;
    private TextView callResult;
    private View callDot;
    private TextView refreshBtn;
    private TextView deviceBtn;
    private final AtomicBoolean calling = new AtomicBoolean(false);

    /** 用户保存的多台电脑：名称自己填，IP 固定 */
    private final List<Device> devices = new ArrayList<Device>();

    private static class Device {
        String name;
        String ip;

        Device(String name, String ip) {
            this.name = name;
            this.ip = ip;
        }
    }

    private SharedPreferences prefs;
    private final List<String> roster = new ArrayList<>();
    private ArrayAdapter<String> nameAdapter;

    private volatile String serverHost = null;
    private volatile int serverPort = DEFAULT_TCP_PORT;
    private final AtomicBoolean busy = new AtomicBoolean(false);
    private String deviceId = "";

    // ------------------------------------------------------------------ 生命周期
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        deviceId = readDeviceId();

        callName = (AutoCompleteTextView) findViewById(R.id.callName);
        callPurpose = (EditText) findViewById(R.id.callPurpose);
        roomInput = (EditText) findViewById(R.id.roomInput);
        callBtn = (Button) findViewById(R.id.callBtn);
        callStatus = (TextView) findViewById(R.id.callStatus);
        callResult = (TextView) findViewById(R.id.callResult);
        callDot = findViewById(R.id.callDot);
        refreshBtn = (TextView) findViewById(R.id.refreshBtn);
        deviceBtn = (TextView) findViewById(R.id.deviceBtn);

        nameAdapter = new ArrayAdapter<String>(this, android.R.layout.simple_dropdown_item_1line, roster);
        loadCachedRoster();
        callName.setAdapter(nameAdapter);
        callName.setText("");
        callPurpose.setText(prefs.getString("purpose", "到办公室"));
        roomInput.setText(prefs.getString("room", ""));

        loadDevices();
        updateDeviceLabel();
        deviceBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                showDeviceDialog();
            }
        });
        refreshBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                refreshConnection(true);
            }
        });

        int[] chips = new int[]{R.id.chip1, R.id.chip2, R.id.chip3};
        for (int id : chips) {
            TextView chip = (TextView) findViewById(id);
            chip.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    callPurpose.setText(((TextView) v).getText());
                }
            });
        }
        callBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                doCall();
            }
        });
        callName.setOnEditorActionListener(new TextView.OnEditorActionListener() {
            @Override
            public boolean onEditorAction(TextView v, int actionId, android.view.KeyEvent event) {
                if (actionId == EditorInfo.IME_ACTION_DONE) {
                    doCall();
                    return true;
                }
                return false;
            }
        });

        refreshConnection(false);
    }

    // ------------------------------------------------------------------ 呼叫
    private void doCall() {
        final String name = callName.getText().toString().trim();
        String purpose = callPurpose.getText().toString().trim();
        if (TextUtils.isEmpty(name)) {
            Toast.makeText(this, "请先填写要呼叫的学生姓名", Toast.LENGTH_SHORT).show();
            callName.requestFocus();
            return;
        }
        if (TextUtils.isEmpty(purpose)) {
            purpose = "到办公室";
        }
        final String finalPurpose = purpose;
        final String room = roomInput.getText().toString().trim().toUpperCase();
        prefs.edit().putString("purpose", purpose).putString("room", room).apply();
        if (!calling.compareAndSet(false, true)) {
            return;
        }
        hideKeyboard();
        callBtn.setEnabled(false);
        setCallResult("正在发送…", COLOR_MUTED);

        String chosenHost = serverHost;
        int chosenPort = serverPort;
        int selected = selectedIndex();
        if (selected >= 0 && selected < devices.size()) {
            Device target = devices.get(selected);
            String targetHost = parseHost(target.ip);
            if (!TextUtils.isEmpty(targetHost)) {
                chosenHost = targetHost;
                chosenPort = parsePort(target.ip);
            }
        }
        final String host = chosenHost;
        final int port = chosenPort;
        new Thread(new Runnable() {
            @Override
            public void run() {
                String message = null;
                String via = "";
                int color = COLOR_OK;
                boolean ok = false;

                if (host != null) {
                    try {
                        JSONObject payload = new JSONObject()
                                .put("t", "call")
                                .put("name", name)
                                .put("purpose", finalPurpose)
                                .put("device", deviceId);
                        JSONObject ack = request(host, port, payload, 4500);
                        if (ack != null) {
                            if (ack.optBoolean("ok")) {
                                ok = true;
                                via = "局域网";
                                message = "✓ 已呼叫：" + name + "\n请" + name + "同学" + finalPurpose
                                        + "\n电脑正在播报（共 5 遍，每 10 秒一遍）";
                            } else {
                                message = "✕ " + ack.optString("msg", "名单里没有这位同学，已屏蔽");
                                color = COLOR_ERR;
                            }
                        }
                    } catch (Exception ignored) {
                    }
                }

                if (message == null) {
                    if (room.length() < 4) {
                        message = "没有连上老师机，也没有填通道码。\n"
                                + "同一 WiFi 下点「刷新」即可自动连接；\n"
                                + "不在同一 WiFi 时，请填电脑端「语音叫号」页显示的 6 位通道码。";
                        color = COLOR_ERR;
                    } else {
                        try {
                            JSONObject body = new JSONObject()
                                    .put("t", "call")
                                    .put("name", name)
                                    .put("purpose", finalPurpose)
                                    .put("device", deviceId)
                                    .put("ts", System.currentTimeMillis() / 1000);
                            int code = httpPost(RELAY_BASE + "classcall-" + room, body.toString());
                            if (code >= 200 && code < 300) {
                                ok = true;
                                via = "公网";
                                message = "✓ 已发送（通道 " + room + "）\n请" + name + "同学"
                                        + finalPurpose + "\n电脑收到后会先核对名单，"
                                        + "名单里没有则不会播报。";
                            } else {
                                message = "✕ 发送失败：中继返回 HTTP " + code;
                                color = COLOR_ERR;
                            }
                        } catch (Exception e) {
                            message = "✕ 发送失败：" + e.getClass().getSimpleName()
                                    + "\n请检查手机网络，或改用同一 WiFi。";
                            color = COLOR_ERR;
                        }
                    }
                }

                final String text = message;
                final int textColor = color;
                final boolean success = ok;
                final String usedVia = via;
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        calling.set(false);
                        callBtn.setEnabled(true);
                        setCallResult(text, textColor);
                        if (success) {
                            vibrate();
                            callName.setText("");
                            setCallState(2, "已通过" + usedVia + "发送 " + name);
                        } else {
                            vibrateShort();
                        }
                    }
                });
            }
        }).start();
    }

    private void setCallState(int level, String text) {
        if (callStatus == null) {
            return;
        }
        callStatus.setText(text);
        if (level == 2) {
            callDot.setBackgroundColor(Color.parseColor("#16A34A"));
        } else if (level == 1) {
            callDot.setBackgroundColor(Color.parseColor("#F59E0B"));
        } else {
            callDot.setBackgroundColor(Color.parseColor("#CBD5E1"));
        }
    }

    private void setCallResult(String text, int color) {
        callResult.setText(text);
        callResult.setTextColor(color);
    }

    private int httpPost(String url, String body) throws IOException {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(url).openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(8000);
            conn.setReadTimeout(8000);
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "text/plain; charset=utf-8");
            conn.setRequestProperty("User-Agent", "ClassCall/1.0");
            byte[] data = body.getBytes("UTF-8");
            conn.setFixedLengthStreamingMode(data.length);
            OutputStream out = conn.getOutputStream();
            out.write(data);
            out.flush();
            out.close();
            int code = conn.getResponseCode();
            if (code >= 200 && code < 300) {
                try {
                    java.io.InputStream in = conn.getInputStream();
                    if (in != null) {
                        in.read();
                        in.close();
                    }
                } catch (Exception ignored) {
                }
            }
            return code;
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    private void loadCachedRoster() {
        String cached = prefs.getString("roster_cache", "");
        if (TextUtils.isEmpty(cached)) {
            return;
        }
        for (String name : cached.split("\n")) {
            String trimmed = name.trim();
            if (!trimmed.isEmpty() && !roster.contains(trimmed)) {
                roster.add(trimmed);
            }
        }
        if (nameAdapter != null) {
            nameAdapter.notifyDataSetChanged();
        }
    }

    private String readDeviceId() {
        try {
            String id = android.provider.Settings.Secure.getString(
                    getContentResolver(), android.provider.Settings.Secure.ANDROID_ID);
            if (!TextUtils.isEmpty(id)) {
                return id;
            }
        } catch (Exception ignored) {
        }
        return Build.MANUFACTURER + "-" + Build.MODEL;
    }

    // ------------------------------------------------------------------ 发现老师机
    private static class Reply {
        String host;
        int port = DEFAULT_TCP_PORT;
        JSONObject pong;

        int total() {
            return pong == null ? 0 : pong.optInt("total", 0);
        }
    }

    private void discover(final boolean manualRefresh) {
        if (!busy.compareAndSet(false, true)) {
            return;
        }
        setCallState(1, "正在寻找老师机…");
        new Thread(new Runnable() {
            @Override
            public void run() {
                Reply reply = null;
                try {
                    String manual = prefs.getString("manual_host", "");
                    if (!TextUtils.isEmpty(manual)) {
                        reply = probeHost(parseHost(manual), parsePort(manual));
                    }
                    if (reply == null) {
                        reply = udpDiscover();
                    }
                    if (reply == null) {
                        String last = prefs.getString("last_host", "");
                        if (!TextUtils.isEmpty(last)) {
                            reply = probeHost(last, prefs.getInt("last_port", DEFAULT_TCP_PORT));
                        }
                    }
                } catch (Exception ignored) {
                } finally {
                    busy.set(false);
                }
                final Reply result = reply;
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        if (result == null) {
                            serverHost = null;
                            setCallState(1, "没有找到老师机，确认已连教室 WiFi 后点「刷新」");
                        } else {
                            adopt(result);
                            loadRoster();
                        }
                    }
                });
            }
        }).start();
    }

    private void adopt(Reply reply) {
        serverHost = reply.host;
        serverPort = reply.port > 0 ? reply.port : DEFAULT_TCP_PORT;
        prefs.edit().putString("last_host", reply.host).putInt("last_port", serverPort).apply();
        setCallState(2, "局域网已连接 " + reply.host + "（名单 " + reply.total() + " 人），可直接呼叫");
    }

    private Reply udpDiscover() {
        DatagramSocket socket = null;
        try {
            socket = new DatagramSocket();
            socket.setBroadcast(true);
            socket.setSoTimeout(700);
            byte[] payload = "{\"t\":\"ping\"}".getBytes("UTF-8");

            List<InetAddress> targets = new ArrayList<InetAddress>();
            try {
                targets.add(InetAddress.getByName("255.255.255.255"));
            } catch (Exception ignored) {
            }
            String subnet = subnetBroadcast();
            if (subnet != null) {
                try {
                    InetAddress addr = InetAddress.getByName(subnet);
                    if (!targets.contains(addr)) {
                        targets.add(addr);
                    }
                } catch (Exception ignored) {
                }
            }
            for (InetAddress target : targets) {
                try {
                    socket.send(new DatagramPacket(payload, payload.length, target, DISCOVERY_PORT));
                } catch (Exception ignored) {
                }
            }

            long deadline = System.currentTimeMillis() + 2200;
            byte[] buffer = new byte[8192];
            while (System.currentTimeMillis() < deadline) {
                try {
                    DatagramPacket packet = new DatagramPacket(buffer, buffer.length);
                    socket.receive(packet);
                    String text = new String(packet.getData(), 0, packet.getLength(), "UTF-8");
                    JSONObject obj = new JSONObject(text);
                    if (!"pong".equals(obj.optString("t"))) {
                        continue;
                    }
                    Reply reply = new Reply();
                    reply.host = packet.getAddress().getHostAddress();
                    reply.port = obj.optInt("tcp", DEFAULT_TCP_PORT);
                    reply.pong = obj;
                    return reply;
                } catch (Exception ignored) {
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (socket != null) {
                socket.close();
            }
        }
        return null;
    }

    private String subnetBroadcast() {
        try {
            WifiManager wifi = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            if (wifi == null || wifi.getDhcpInfo() == null) {
                return null;
            }
            DhcpInfo info = wifi.getDhcpInfo();
            int ip = info.ipAddress;
            int mask = info.netmask;
            if (ip == 0 || mask == 0) {
                return null;
            }
            int broadcast = (ip & mask) | ~mask;
            return String.format("%d.%d.%d.%d",
                    (broadcast >> 24) & 0xFF, (broadcast >> 16) & 0xFF,
                    (broadcast >> 8) & 0xFF, broadcast & 0xFF);
        } catch (Exception e) {
            return null;
        }
    }

    private Reply probeHost(String host, int port) {
        try {
            JSONObject pong = request(host, port, new JSONObject().put("t", "ping"), 2500);
            if (pong != null && "pong".equals(pong.optString("t"))) {
                Reply reply = new Reply();
                reply.host = host;
                reply.port = pong.optInt("tcp", port);
                reply.pong = pong;
                return reply;
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    private String parseHost(String spec) {
        if (spec == null) {
            return "";
        }
        int idx = spec.indexOf(':');
        return idx > 0 ? spec.substring(0, idx).trim() : spec.trim();
    }

    private int parsePort(String spec) {
        try {
            int idx = spec == null ? -1 : spec.indexOf(':');
            if (idx > 0) {
                return Integer.parseInt(spec.substring(idx + 1).trim());
            }
        } catch (Exception ignored) {
        }
        return DEFAULT_TCP_PORT;
    }

    // ------------------------------------------------------------------ 名单
    private void loadRoster() {
        final String host = serverHost;
        final int port = serverPort;
        if (host == null) {
            return;
        }
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    JSONObject reply = request(host, port, new JSONObject().put("t", "roster"), 4000);
                    if (reply == null || !reply.optBoolean("ok")) {
                        return;
                    }
                    final JSONArray students = reply.optJSONArray("students");
                    if (students == null) {
                        return;
                    }
                    final Set<String> names = new LinkedHashSet<String>();
                    for (int i = 0; i < students.length(); i++) {
                        JSONObject s = students.optJSONObject(i);
                        if (s != null) {
                            String name = s.optString("name", "");
                            if (!name.isEmpty()) {
                                names.add(name);
                            }
                        }
                    }
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            roster.clear();
                            roster.addAll(names);
                            nameAdapter.notifyDataSetChanged();
                            prefs.edit().putString("roster_cache",
                                    TextUtils.join("\n", names)).apply();
                        }
                    });
                } catch (Exception ignored) {
                }
            }
        }).start();
    }

    private void hideKeyboard() {
        try {
            InputMethodManager imm = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
            if (imm != null) {
                imm.hideSoftInputFromWindow(callName.getWindowToken(), 0);
            }
        } catch (Exception ignored) {
        }
    }

    private void vibrate() {
        try {
            Vibrator v = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
            if (v == null || !v.hasVibrator()) {
                return;
            }
            if (Build.VERSION.SDK_INT >= 26) {
                v.vibrate(VibrationEffect.createOneShot(50, VibrationEffect.DEFAULT_AMPLITUDE));
            } else {
                v.vibrate(50);
            }
        } catch (Exception ignored) {
        }
    }

    private void vibrateShort() {
        try {
            Vibrator v = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
            if (v == null || !v.hasVibrator()) {
                return;
            }
            long[] pattern = {0, 40, 60, 40};
            if (Build.VERSION.SDK_INT >= 26) {
                v.vibrate(VibrationEffect.createWaveform(pattern, -1));
            } else {
                v.vibrate(pattern, -1);
            }
        } catch (Exception ignored) {
        }
    }

    // ------------------------------------------------------------------ 多台电脑
    private void loadDevices() {
        devices.clear();
        String raw = prefs.getString("devices", "");
        if (!TextUtils.isEmpty(raw)) {
            try {
                JSONArray array = new JSONArray(raw);
                for (int i = 0; i < array.length(); i++) {
                    JSONObject item = array.optJSONObject(i);
                    if (item == null) {
                        continue;
                    }
                    String name = item.optString("name", "").trim();
                    String ip = item.optString("ip", "").trim();
                    if (TextUtils.isEmpty(ip)) {
                        continue;
                    }
                    if (TextUtils.isEmpty(name)) {
                        name = "电脑" + (devices.size() + 1);
                    }
                    devices.add(new Device(name, ip));
                }
            } catch (Exception ignored) {
            }
        }
        // 老版本只有一个手动地址，迁移成第一台电脑
        String legacy = prefs.getString("manual_host", "");
        if (!TextUtils.isEmpty(legacy)) {
            boolean exists = false;
            for (Device d : devices) {
                if (d.ip.equals(legacy)) {
                    exists = true;
                    break;
                }
            }
            if (!exists) {
                devices.add(new Device("电脑" + (devices.size() + 1), legacy));
            }
            prefs.edit().remove("manual_host").apply();
            saveDevices();
        }
    }

    private void saveDevices() {
        JSONArray array = new JSONArray();
        for (Device d : devices) {
            try {
                JSONObject item = new JSONObject();
                item.put("name", d.name);
                item.put("ip", d.ip);
                array.put(item);
            } catch (Exception ignored) {
            }
        }
        prefs.edit().putString("devices", array.toString()).apply();
    }

    private int selectedIndex() {
        int index = prefs.getInt("selected_device", -1);
        if (index < -1 || index >= devices.size()) {
            index = -1;
        }
        return index;
    }

    private void updateDeviceLabel() {
        if (deviceBtn == null) {
            return;
        }
        int index = selectedIndex();
        if (index >= 0 && index < devices.size()) {
            Device d = devices.get(index);
            deviceBtn.setText(d.name + " · " + d.ip);
        } else {
            deviceBtn.setText("自动发现（同一 WiFi）");
        }
    }

    private int dp(int value) {
        return (int) (getResources().getDisplayMetrics().density * value);
    }

    /** 选中的电脑 / 自动发现，重新建立连接 */
    private void refreshConnection(final boolean manual) {
        final int index = selectedIndex();
        if (index >= 0 && index < devices.size()) {
            final Device device = devices.get(index);
            final String host = parseHost(device.ip);
            final int port = parsePort(device.ip);
            setCallState(1, "正在连接 " + device.name + "…");
            new Thread(new Runnable() {
                @Override
                public void run() {
                    final Reply reply = probeHost(host, port);
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            if (reply != null) {
                                serverHost = reply.host;
                                serverPort = reply.port;
                                loadRoster();
                                setCallState(2, "已连接 " + device.name + "（名单 " + reply.total() + " 人）");
                            } else {
                                serverHost = null;
                                serverPort = port;
                                setCallState(1, "连不上 " + device.name + "（" + device.ip + "），点「刷新」重试");
                            }
                        }
                    });
                }
            }).start();
        } else {
            discover(manual);
        }
    }

    /** 选择 / 管理电脑的弹窗 */
    private void showDeviceDialog() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(16), dp(6), dp(16), dp(4));

        TextView tip = new TextView(this);
        tip.setText("选一台电脑，再点「呼叫」就发到它。名称可以自己改，IP 固定填电脑上显示的地址。");
        tip.setTextSize(12);
        tip.setTextColor(Color.parseColor("#64748B"));
        tip.setPadding(0, 0, 0, dp(6));
        root.addView(tip);

        ScrollView scroll = new ScrollView(this);
        LinearLayout list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(list);
        root.addView(scroll);

        final AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("发送到哪台电脑")
                .setView(root)
                .setNegativeButton("关闭", null)
                .create();

        list.addView(buildDeviceRow(-1, "自动发现", "同一 WiFi 下自动找教室电脑", dialog));

        int active = selectedIndex();
        for (int i = 0; i < devices.size(); i++) {
            Device d = devices.get(i);
            list.addView(buildDeviceRow(i, d.name, d.ip, dialog));
        }
        if (active >= devices.size()) {
            prefs.edit().putInt("selected_device", -1).apply();
        }

        TextView add = new TextView(this);
        add.setText("＋ 添加电脑");
        add.setTextSize(15);
        add.setTextColor(Color.parseColor("#2563EB"));
        add.setGravity(android.view.Gravity.CENTER);
        add.setPadding(0, dp(16), 0, dp(16));
        add.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                dialog.dismiss();
                showDeviceEditor(-1);
            }
        });
        list.addView(add);

        dialog.show();
    }

    private View buildDeviceRow(final int index, String title, String subtitle,
                                final AlertDialog dialog) {
        boolean active = (index == selectedIndex());

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(android.view.Gravity.CENTER_VERTICAL);
        row.setPadding(dp(10), dp(12), dp(8), dp(12));
        if (active) {
            android.graphics.drawable.GradientDrawable bg = new android.graphics.drawable.GradientDrawable();
            bg.setColor(Color.parseColor("#EAF2FF"));
            bg.setCornerRadius(dp(12));
            row.setBackgroundDrawable(bg);
        }

        LinearLayout texts = new LinearLayout(this);
        texts.setOrientation(LinearLayout.VERTICAL);
        texts.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

        TextView nameView = new TextView(this);
        nameView.setText(active ? title + "  ✓ 使用中" : title);
        nameView.setTextSize(16);
        nameView.setTextColor(Color.parseColor(active ? "#1D4ED8" : "#0F172A"));
        texts.addView(nameView);

        TextView ipView = new TextView(this);
        ipView.setText(subtitle);
        ipView.setTextSize(12);
        ipView.setTextColor(Color.parseColor("#64748B"));
        ipView.setPadding(0, dp(2), 0, 0);
        texts.addView(ipView);

        row.addView(texts);

        if (index >= 0) {
            TextView edit = new TextView(this);
            edit.setText("编辑");
            edit.setTextSize(12);
            edit.setTextColor(Color.parseColor("#2563EB"));
            edit.setPadding(dp(12), dp(8), dp(4), dp(8));
            edit.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    dialog.dismiss();
                    showDeviceEditor(index);
                }
            });
            row.addView(edit);
        }

        row.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                prefs.edit().putInt("selected_device", index).apply();
                updateDeviceLabel();
                dialog.dismiss();
                refreshConnection(false);
                String label = index < 0 ? "自动发现（同一 WiFi）" : devices.get(index).name;
                Toast.makeText(MainActivity.this, "发送到：" + label, Toast.LENGTH_SHORT).show();
            }
        });
        return row;
    }

    /** 添加 / 编辑一台电脑 */
    private void showDeviceEditor(final int index) {
        final Device existing = (index >= 0 && index < devices.size()) ? devices.get(index) : null;

        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        wrap.setPadding(dp(20), dp(8), dp(20), 0);

        TextView tip = new TextView(this);
        tip.setText("名称自己填（例如 教室电脑），IP 填电脑端右上角显示的地址。");
        tip.setTextSize(12);
        tip.setTextColor(Color.parseColor("#64748B"));
        wrap.addView(tip);

        final EditText nameInput = new EditText(this);
        nameInput.setHint("名称，例如 教室电脑");
        nameInput.setSingleLine(true);
        if (existing != null) {
            nameInput.setText(existing.name);
        }
        wrap.addView(nameInput);

        final EditText ipInput = new EditText(this);
        ipInput.setHint("IP，例如 192.168.1.5 或 192.168.1.5:45679");
        ipInput.setSingleLine(true);
        if (existing != null) {
            ipInput.setText(existing.ip);
        }
        wrap.addView(ipInput);

        AlertDialog.Builder builder = new AlertDialog.Builder(this)
                .setTitle(existing == null ? "添加电脑" : "编辑电脑")
                .setView(wrap)
                .setPositiveButton("保存", null)
                .setNegativeButton("取消", null);
        if (existing != null) {
            builder.setNeutralButton("删除", null);
        }
        final AlertDialog dialog = builder.create();
        dialog.setOnShowListener(new android.content.DialogInterface.OnShowListener() {
            @Override
            public void onShow(android.content.DialogInterface d) {
                ((AlertDialog) d).getButton(AlertDialog.BUTTON_POSITIVE)
                        .setOnClickListener(new View.OnClickListener() {
                            @Override
                            public void onClick(View v) {
                                String name = nameInput.getText().toString().trim();
                                String ip = ipInput.getText().toString().trim();
                                if (TextUtils.isEmpty(ip)) {
                                    Toast.makeText(MainActivity.this, "请填写 IP 地址", Toast.LENGTH_SHORT).show();
                                    return;
                                }
                                if (parseHost(ip).length() < 3) {
                                    Toast.makeText(MainActivity.this, "IP 格式不对，例如 192.168.1.5",
                                            Toast.LENGTH_SHORT).show();
                                    return;
                                }
                                if (TextUtils.isEmpty(name)) {
                                    name = "电脑" + (devices.size() + 1);
                                }
                                if (existing == null) {
                                    devices.add(new Device(name, ip));
                                    prefs.edit().putInt("selected_device", devices.size() - 1).apply();
                                } else {
                                    existing.name = name;
                                    existing.ip = ip;
                                }
                                saveDevices();
                                updateDeviceLabel();
                                d.dismiss();
                                showDeviceDialog();
                                refreshConnection(false);
                            }
                        });
                if (existing != null) {
                    ((AlertDialog) d).getButton(AlertDialog.BUTTON_NEUTRAL)
                            .setOnClickListener(new View.OnClickListener() {
                                @Override
                                public void onClick(View v) {
                                    int current = selectedIndex();
                                    devices.remove(index);
                                    if (current == index) {
                                        prefs.edit().putInt("selected_device", -1).apply();
                                    } else if (current > index) {
                                        prefs.edit().putInt("selected_device", current - 1).apply();
                                    }
                                    saveDevices();
                                    updateDeviceLabel();
                                    d.dismiss();
                                    showDeviceDialog();
                                    refreshConnection(false);
                                }
                            });
                }
            }
        });
        dialog.show();
    }


    // ------------------------------------------------------------------ 网络
    private JSONObject request(String host, int port, JSONObject payload, int timeoutMs) throws Exception {
        Socket socket = new Socket();
        try {
            socket.connect(new InetSocketAddress(host, port), 3000);
            socket.setSoTimeout(timeoutMs);
            OutputStream out = socket.getOutputStream();
            out.write((payload.toString() + "\n").getBytes("UTF-8"));
            out.flush();
            BufferedReader reader = new BufferedReader(new InputStreamReader(socket.getInputStream(), "UTF-8"));
            String line = reader.readLine();
            if (line == null) {
                return null;
            }
            return new JSONObject(line);
        } finally {
            try {
                socket.close();
            } catch (Exception ignored) {
            }
        }
    }
}
