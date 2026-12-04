import SwiftUI

struct ContentView: View {
    @StateObject private var vm = CallViewModel()
    @StateObject private var store = DeviceStore()
    @FocusState private var nameFocused: Bool
    @State private var showDevices = false

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollView {
                VStack(spacing: 14) {
                    callCard
                    transportCard
                    callButton
                    resultCard
                    footer
                }
                .padding(.horizontal, 16)
                .padding(.top, 16)
                .padding(.bottom, 28)
            }
        }
        .background(Color(hex: 0xF1F5F9))
        .sheet(isPresented: $showDevices) {
            DeviceListSheet(store: store)
        }
        .onAppear { syncTarget() }
        .onChange(of: store.selectedID) { _ in syncTarget() }
        .onChange(of: store.devices) { _ in syncTarget() }
        .onChange(of: vm.hostText) { _ in vm.refreshStatus() }
        .onChange(of: vm.room) { _ in vm.refreshStatus() }
    }

    // MARK: - 顶栏
    private var header: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("班级远程点名")
                .font(.system(size: 25, weight: .bold))
                .foregroundColor(.white)
            Text("老师呼叫学生 · 电脑自动核对名单并播报")
                .font(.system(size: 13))
                .foregroundColor(Color(hex: 0xA9C1D8))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 22)
        .padding(.top, 14)
        .padding(.bottom, 20)
        .background(Color(hex: 0x16324F).ignoresSafeArea(edges: .top))
    }

    // MARK: - 呼叫卡片
    private var callCard: some View {
        VStack(alignment: .leading, spacing: 0) {
            label("呼叫哪位同学")
            TextField("输入学生姓名", text: $vm.name)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled(true)
                .submitLabel(.send)
                .focused($nameFocused)
                .onSubmit { vm.send() }
                .inputBox()
                .padding(.top, 8)

            if nameFocused && !vm.suggestions.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(vm.suggestions, id: \.self) { item in
                            Button {
                                vm.name = item
                                nameFocused = false
                            } label: {
                                Text(item)
                                    .font(.system(size: 12))
                                    .foregroundColor(Color(hex: 0x2563EB))
                                    .padding(.horizontal, 10)
                                    .frame(height: 28)
                                    .background(RoundedRectangle(cornerRadius: 14)
                                        .fill(Color(hex: 0xEFF4FF)))
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
                .padding(.top, 8)
            }

            label("叫他去哪里").padding(.top, 14)
            TextField("到办公室", text: $vm.purpose)
                .submitLabel(.send)
                .onSubmit { vm.send() }
                .inputBox()
                .padding(.top, 8)

            HStack(spacing: 8) {
                ForEach(["到办公室", "到年级组", "回教室"], id: \.self) { text in
                    Button {
                        vm.setPurpose(text)
                    } label: {
                        Text(text)
                            .font(.system(size: 12))
                            .foregroundColor(Color(hex: 0x475569))
                            .padding(.horizontal, 12)
                            .frame(height: 34)
                            .background(RoundedRectangle(cornerRadius: 17)
                                .fill(Color(hex: 0xF1F5F9)))
                            .overlay(RoundedRectangle(cornerRadius: 17)
                                .stroke(Color(hex: 0xE2E8F0), lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.top, 10)
        }
        .padding(18)
        .background(RoundedRectangle(cornerRadius: 16).fill(Color.white))
    }

    // MARK: - 连接方式
    private var transportCard: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("通道码（电脑端「语音叫号」页显示，不在同一 WiFi 时必填）")
                .font(.system(size: 12))
                .foregroundColor(Color(hex: 0x64748B))
            TextField("例如 H6776Y", text: $vm.room)
                .textInputAutocapitalization(.characters)
                .autocorrectionDisabled(true)
                .inputBox()
                .padding(.top, 8)

            HStack(spacing: 8) {
                Circle()
                    .fill(statusColor)
                    .frame(width: 10, height: 10)
                Text(vm.statusText)
                    .font(.system(size: 12))
                    .foregroundColor(Color(hex: 0x64748B))
                Spacer()
            }
            .padding(.top, 10)

            Text("发送到哪台电脑（可以存多台，名称自己填）")
                .font(.system(size: 12))
                .foregroundColor(Color(hex: 0x64748B))
                .padding(.top, 12)
            Button {
                showDevices = true
            } label: {
                HStack(spacing: 10) {
                    Image(systemName: "desktopcomputer")
                        .foregroundColor(Color(hex: 0x2563EB))
                    VStack(alignment: .leading, spacing: 2) {
                        Text("发送到")
                            .font(.system(size: 11))
                            .foregroundColor(Color(hex: 0x64748B))
                        Text(store.targetLabel)
                            .font(.system(size: 16, weight: .semibold))
                            .foregroundColor(Color(hex: 0x1D4ED8))
                            .lineLimit(1)
                    }
                    Spacer()
                    Image(systemName: "chevron.right")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundColor(Color(hex: 0x94A3B8))
                }
                .padding(.horizontal, 14)
                .frame(height: 58)
                .background(RoundedRectangle(cornerRadius: 14).fill(Color(hex: 0xEAF2FF)))
                .overlay(RoundedRectangle(cornerRadius: 14)
                    .stroke(Color(hex: 0xBBD2FF), lineWidth: 1))
            }
            .buttonStyle(.plain)
            .padding(.top, 8)
        }
        .padding(16)
        .background(RoundedRectangle(cornerRadius: 16).fill(Color.white))
    }

    // MARK: - 呼叫按钮
    private var callButton: some View {
        Button {
            nameFocused = false
            vm.send()
        } label: {
            ZStack {
                RoundedRectangle(cornerRadius: 18).fill(Color(hex: 0x2563EB))
                if vm.sending {
                    ProgressView()
                        .progressViewStyle(CircularProgressViewStyle(tint: .white))
                } else {
                    Text("呼  叫")
                        .font(.system(size: 20, weight: .bold))
                        .foregroundColor(.white)
                }
            }
            .frame(height: 64)
        }
        .buttonStyle(.plain)
        .disabled(vm.sending)
        .opacity(vm.sending ? 0.8 : 1)
    }

    // MARK: - 结果
    private var resultCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("呼叫结果")
                .font(.system(size: 13))
                .foregroundColor(Color(hex: 0x334155))
            Text(vm.resultText)
                .font(.system(size: 14))
                .foregroundColor(resultColor)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(16)
        .background(RoundedRectangle(cornerRadius: 16).fill(Color.white))
    }

    private var footer: some View {
        Text("名字要和电脑端名单一字不差；对不上的姓名，电脑会直接屏蔽，不会播报。")
            .font(.system(size: 12))
            .foregroundColor(Color(hex: 0x94A3B8))
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 4)
    }

    // MARK: - 目标同步
    private func syncTarget() {
        vm.hostText = store.selected?.ip ?? ""
    }

    // MARK: - 小工具
    private func label(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 13))
            .foregroundColor(Color(hex: 0x334155))
    }

    private var statusColor: Color {
        if CallViewModel.parseHost(vm.hostText) != nil {
            return Color(hex: 0x16A34A)
        }
        if vm.room.trimmingCharacters(in: .whitespaces).count >= 4 {
            return Color(hex: 0x16A34A)
        }
        return Color(hex: 0xCBD5E1)
    }

    private var resultColor: Color {
        switch vm.resultLevel {
        case 1: return Color(hex: 0x0F9D58)
        case 2: return Color(hex: 0xE0435C)
        default: return Color(hex: 0x64748B)
        }
    }
}

// MARK: - 输入框样式
private struct InputBox: ViewModifier {
    func body(content: Content) -> some View {
        content
            .font(.system(size: 17))
            .foregroundColor(Color(hex: 0x0F172A))
            .padding(.horizontal, 14)
            .frame(height: 52)
            .background(RoundedRectangle(cornerRadius: 12).fill(Color(hex: 0xF8FAFC)))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(Color(hex: 0xE2E8F0), lineWidth: 1))
    }
}

extension View {
    func inputBox() -> some View {
        modifier(InputBox())
    }
}

extension Color {
    init(hex: UInt32, alpha: Double = 1.0) {
        self.init(.sRGB,
                  red: Double((hex >> 16) & 0xFF) / 255.0,
                  green: Double((hex >> 8) & 0xFF) / 255.0,
                  blue: Double(hex & 0xFF) / 255.0,
                  opacity: alpha)
    }
}

struct ContentView_Previews: PreviewProvider {
    static var previews: some View {
        ContentView()
    }
}
