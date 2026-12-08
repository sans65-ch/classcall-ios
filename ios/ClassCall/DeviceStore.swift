import SwiftUI
import Combine

/// 一台保存下来的电脑：名称自己填，IP 固定
struct Device: Identifiable, Codable, Hashable {
    var id: UUID = UUID()
    var name: String
    var ip: String
}

final class DeviceStore: ObservableObject {
    @Published var devices: [Device] = []
    @Published var selectedID: UUID?

    private let listKey = "devices"
    private let selectedKey = "selected_device"

    init() {
        load()
    }

    var selected: Device? {
        guard let id = selectedID else { return nil }
        return devices.first { $0.id == id }
    }

    var targetLabel: String {
        if let device = selected {
            return device.name + " · " + device.ip
        }
        if devices.isEmpty {
            return "点这里添加电脑地址"
        }
        return "不指定（走通道码）"
    }

    func add(name: String, ip: String) {
        let cleanIP = ip.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanIP.isEmpty else { return }
        let cleanName = name.trimmingCharacters(in: .whitespacesAndNewlines)
        let device = Device(name: cleanName.isEmpty ? "电脑\(devices.count + 1)" : cleanName,
                            ip: cleanIP)
        devices.append(device)
        selectedID = device.id
        save()
    }

    func update(_ device: Device, name: String, ip: String) {
        guard let index = devices.firstIndex(where: { $0.id == device.id }) else { return }
        let cleanIP = ip.trimmingCharacters(in: .whitespacesAndNewlines)
        if !cleanIP.isEmpty {
            devices[index].ip = cleanIP
        }
        let cleanName = name.trimmingCharacters(in: .whitespacesAndNewlines)
        devices[index].name = cleanName.isEmpty ? "电脑\(index + 1)" : cleanName
        save()
    }

    func remove(_ device: Device) {
        devices.removeAll { $0.id == device.id }
        if selectedID == device.id {
            selectedID = nil
        }
        save()
    }

    func select(_ device: Device?) {
        selectedID = device?.id
        save()
    }

    private func load() {
        let defaults = UserDefaults.standard
        if let data = defaults.data(forKey: listKey),
           let list = try? JSONDecoder().decode([Device].self, from: data) {
            devices = list
        }
        if let text = defaults.string(forKey: selectedKey),
           let id = UUID(uuidString: text) {
            selectedID = id
        }
    }

    private func save() {
        let defaults = UserDefaults.standard
        if let data = try? JSONEncoder().encode(devices) {
            defaults.set(data, forKey: listKey)
        }
        if let id = selectedID {
            defaults.set(id.uuidString, forKey: selectedKey)
        } else {
            defaults.removeObject(forKey: selectedKey)
        }
    }
}

/// 选择 / 管理电脑的弹窗
struct DeviceListSheet: View {
    @Environment(\.presentationMode) private var presentation
    @ObservedObject var store: DeviceStore

    @State private var editing: Device?
    @State private var showEditor = false

    var body: some View {
        NavigationView {
            List {
                Section(header: Text("发送到")) {
                    Button {
                        store.select(nil)
                        presentation.wrappedValue.dismiss()
                    } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("不指定（走通道码）")
                                    .foregroundColor(Color(hex: 0x0F172A))
                                Text("不在同一 WiFi 时用公网中继")
                                    .font(.system(size: 12))
                                    .foregroundColor(Color(hex: 0x64748B))
                            }
                            Spacer()
                            if store.selectedID == nil {
                                Image(systemName: "checkmark")
                                    .foregroundColor(Color(hex: 0x2563EB))
                            }
                        }
                    }
                }

                Section(header: Text("我的电脑")) {
                    ForEach(store.devices) { device in
                        HStack {
                            Button {
                                store.select(device)
                                presentation.wrappedValue.dismiss()
                            } label: {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(device.name)
                                        .foregroundColor(Color(hex: 0x0F172A))
                                    Text(device.ip)
                                        .font(.system(size: 12))
                                        .foregroundColor(Color(hex: 0x64748B))
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
                            }

                            if store.selectedID == device.id {
                                Image(systemName: "checkmark")
                                    .foregroundColor(Color(hex: 0x2563EB))
                            }

                            Button {
                                editing = device
                                showEditor = true
                            } label: {
                                Text("编辑")
                                    .font(.system(size: 13))
                                    .foregroundColor(Color(hex: 0x2563EB))
                            }
                            .buttonStyle(BorderlessButtonStyle())
                        }
                    }
                    .onDelete { offsets in
                        for index in offsets {
                            store.remove(store.devices[index])
                        }
                    }

                    Button {
                        editing = nil
                        showEditor = true
                    } label: {
                        Label("添加电脑", systemImage: "plus.circle")
                    }
                }
            }
            .listStyle(InsetGroupedListStyle())
            .navigationTitle("发送到哪台电脑")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button("关闭") { presentation.wrappedValue.dismiss() }
                }
            }
            .sheet(isPresented: $showEditor) {
                DeviceEditorSheet(store: store, device: editing)
            }
        }
    }
}

/// 添加 / 编辑一台电脑
struct DeviceEditorSheet: View {
    @Environment(\.presentationMode) private var presentation
    @ObservedObject var store: DeviceStore
    let device: Device?

    @State private var name: String = ""
    @State private var ip: String = ""

    var body: some View {
        NavigationView {
            Form {
                Section(header: Text("名称（自己填）")) {
                    TextField("例如 教室电脑", text: $name)
                }
                Section(header: Text("电脑地址 IP（固定）")) {
                    TextField("例如 192.168.1.5", text: $ip)
                        .keyboardType(.numbersAndPunctuation)
                        .autocapitalization(.none)
                        .disableAutocorrection(true)
                }
                Section {
                    Button("保存") {
                        if let current = device {
                            store.update(current, name: name, ip: ip)
                        } else {
                            store.add(name: name, ip: ip)
                        }
                        presentation.wrappedValue.dismiss()
                    }
                }
            }
            .navigationTitle(device == nil ? "添加电脑" : "编辑电脑")
            .navigationBarTitleDisplayMode(.inline)
            .onAppear {
                name = device?.name ?? ""
                ip = device?.ip ?? ""
            }
            .toolbar {
                ToolbarItem(placement: .navigationBarLeading) {
                    Button("取消") { presentation.wrappedValue.dismiss() }
                }
            }
        }
    }
}
