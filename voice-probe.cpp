// Build with build-voice.cmd from a Visual Studio Native Tools command prompt.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <audioclient.h>
#include <audioclientactivationparams.h>
#include <mmdeviceapi.h>
#include <propidl.h>
#include <wrl.h>
#include <wrl/implements.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cwchar>
#include <memory>
#include <stdexcept>

using Microsoft::WRL::ComPtr;
using Microsoft::WRL::RuntimeClass;
using Microsoft::WRL::RuntimeClassFlags;
using Microsoft::WRL::ClassicCom;
using Microsoft::WRL::FtmBase;

static void check(HRESULT result, const char* stage) {
    if (FAILED(result)) {
        std::fprintf(stderr, "%s failed (0x%08lx)\n", stage, static_cast<unsigned long>(result));
        throw std::runtime_error(stage);
    }
}

struct CloseHandleDeleter {
    void operator()(void* value) const { if (value) CloseHandle(value); }
};
using Handle = std::unique_ptr<void, CloseHandleDeleter>;

class Completion final : public RuntimeClass<RuntimeClassFlags<ClassicCom>,
    IActivateAudioInterfaceCompletionHandler, FtmBase> {
public:
    Handle ready{CreateEventW(nullptr, TRUE, FALSE, nullptr)};
    HRESULT result = E_PENDING;
    ComPtr<IAudioClient> client;

    STDMETHODIMP ActivateCompleted(IActivateAudioInterfaceAsyncOperation* operation) override {
        ComPtr<IUnknown> object;
        HRESULT activation = E_FAIL;
        result = operation->GetActivateResult(&activation, object.GetAddressOf());
        if (SUCCEEDED(result)) result = activation;
        if (SUCCEEDED(result)) result = object.As(&client);
        SetEvent(ready.get());
        return S_OK;
    }
};

static constexpr size_t window_size = 2048;
static constexpr double sample_rate = 44100.;
static constexpr double tau = 6.283185307179586;

class Spectrum {
    std::array<double, window_size> samples{};
    std::array<double, window_size> weighting{};
    size_t count = 0;
    unsigned windows = 0;
    std::array<double, 4> peak{};

    double energy(double frequency) const {
        const double coefficient = 2. * std::cos(tau * frequency / sample_rate);
        double previous = 0., older = 0.;
        for (size_t i = 0; i < window_size; ++i) {
            const double next = samples[i] + coefficient * previous - older;
            older = previous;
            previous = next;
        }
        return std::max(0., previous * previous + older * older - coefficient * previous * older);
    }

public:
    Spectrum() {
        for (size_t i = 0; i < window_size; ++i)
            weighting[i] = .5 - .5 * std::cos(tau * i / (window_size - 1));
    }

    void push(double mono, double power) {
        samples[count] = mono * weighting[count];
        ++count;
        sum += power;
        if (count != window_size) return;
        peak[0] = std::max(peak[0], std::sqrt(sum / window_size));
        // Frequency buckets of approximately 21.5 Hz. Limit the diagnostic to 8 kHz.
        std::array<double, 3> bands{};
        for (int bin = 3; bin <= 371; ++bin) {
            const double hz = sample_rate * bin / window_size;
            bands[hz < 250 ? 0 : hz < 2200 ? 1 : 2] += energy(hz);
        }
        for (size_t band = 0; band < bands.size(); ++band) {
            const double rms = std::sqrt(bands[band] / .1875) / window_size;
            peak[band + 1] = std::max(peak[band + 1], std::min(1., std::max(0., rms - .002) * 8.));
        }
        count = 0;
        sum = 0.;
        ++windows;
    }

    void report() {
        const bool active = peak[0] > .004;
        std::printf("{\"voice\":\"%s\",\"rms\":%.5f,\"low\":%.4f,\"mid\":%.4f,\"high\":%.4f,\"windows\":%u}\n",
            active ? "playback" : "quiet", peak[0], peak[1], peak[2], peak[3], windows);
        std::fflush(stdout);
        peak.fill(0.);
        windows = 0;
    }

private:
    double sum = 0.;
};

static int capture(DWORD pid, unsigned seconds, bool saved_app) {
    Handle target(OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, FALSE, pid));
    wchar_t path[32768];
    DWORD size = ARRAYSIZE(path);
    if (!target || !QueryFullProcessImageNameW(target.get(), 0, path, &size)) {
        std::fputs("Cannot inspect the selected audio process.\n", stderr);
        return 2;
    }
    const wchar_t* filename = std::wcsrchr(path, L'\\');
    if (!saved_app && (!filename || _wcsicmp(filename + 1, L"ChatGPT.exe"))) {
        std::fputs("Select a ChatGPT.exe PID. Browser and other executable PIDs are rejected.\n", stderr);
        return 2;
    }
    AUDIOCLIENT_ACTIVATION_PARAMS params{};
    params.ActivationType = AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK;
    params.ProcessLoopbackParams.TargetProcessId = pid;
    params.ProcessLoopbackParams.ProcessLoopbackMode = PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE;
    PROPVARIANT payload{};
    payload.vt = VT_BLOB;
    payload.blob.cbSize = sizeof(params);
    payload.blob.pBlobData = reinterpret_cast<BYTE*>(&params);

    auto completion = Microsoft::WRL::Make<Completion>();
    if (!completion || !completion->ready) throw std::runtime_error("Cannot allocate activation handler");
    ComPtr<IActivateAudioInterfaceAsyncOperation> activation;
    check(ActivateAudioInterfaceAsync(VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK, __uuidof(IAudioClient),
        &payload, completion.Get(), activation.GetAddressOf()), "Process loopback activation");
    if (WaitForSingleObject(completion->ready.get(), 8000) != WAIT_OBJECT_0)
        throw std::runtime_error("Audio activation timed out");
    check(completion->result, "Process loopback activation result");
    if (!completion->client) throw std::runtime_error("No process loopback client");
    WAVEFORMATEX format{};
    format.wFormatTag = WAVE_FORMAT_PCM;
    format.nChannels = 2;
    format.nSamplesPerSec = static_cast<DWORD>(sample_rate);
    format.wBitsPerSample = 16;
    format.nBlockAlign = 4;
    format.nAvgBytesPerSec = format.nSamplesPerSec * format.nBlockAlign;
    auto& client = completion->client;
    check(client->Initialize(AUDCLNT_SHAREMODE_SHARED,
        AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_EVENTCALLBACK | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,
        2000000, 0, &format, nullptr), "Initialize capture");
    Handle packet(CreateEventW(nullptr, FALSE, FALSE, nullptr));
    if (!packet) throw std::runtime_error("Cannot allocate packet event");
    check(client->SetEventHandle(packet.get()), "Set capture event");
    ComPtr<IAudioCaptureClient> stream;
    check(client->GetService(IID_PPV_ARGS(stream.GetAddressOf())), "Get capture stream");
    check(client->Start(), "Start capture");
    std::printf("{\"voice\":\"attached\",\"pid\":%lu}\n", pid);
    std::fflush(stdout);
    Spectrum spectrum;
    const auto deadline = GetTickCount64() + 1000ull * seconds;
    constexpr ULONGLONG report_interval_ms = 65;
    auto report_at = GetTickCount64() + report_interval_ms;
    HANDLE signals[] = {target.get(), packet.get()};
    while (GetTickCount64() < deadline) {
        const auto signal = WaitForMultipleObjects(2, signals, FALSE, 50);
        if (signal == WAIT_OBJECT_0) {
            std::puts("{\"voice\":\"disconnected\"}");
            break;
        }
        if (signal == WAIT_FAILED) throw std::runtime_error("Capture wait failed");
        if (signal == WAIT_OBJECT_0 + 1) {
            UINT32 pending = 0;
            check(stream->GetNextPacketSize(&pending), "Read packet size");
            while (pending) {
                BYTE* data = nullptr;
                UINT32 frames = 0;
                DWORD flags = 0;
                check(stream->GetBuffer(&data, &frames, &flags, nullptr, nullptr), "Read audio packet");
                const auto* pcm = reinterpret_cast<const short*>(data);
                const bool silent = !pcm || (flags & AUDCLNT_BUFFERFLAGS_SILENT);
                for (UINT32 i = 0; i < frames; ++i) {
                    const double left = silent ? 0. : pcm[2 * i] / 32768.;
                    const double right = silent ? 0. : pcm[2 * i + 1] / 32768.;
                    spectrum.push((left + right) / 2., (left * left + right * right) / 2.);
                }
                check(stream->ReleaseBuffer(frames), "Release audio packet");
                check(stream->GetNextPacketSize(&pending), "Read packet size");
            }
        }
        if (GetTickCount64() >= report_at) {
            spectrum.report();
            report_at = GetTickCount64() + report_interval_ms;
        }
    }
    check(client->Stop(), "Stop capture");
    return 0;
}

int wmain(int argc, wchar_t** argv) {
    wchar_t* end = nullptr;
    const bool saved_app = argc == 4 && std::wcscmp(argv[3], L"--saved-app") == 0;
    const auto pid = argc >= 2 ? std::wcstoul(argv[1], &end, 10) : 0;
    if (argc < 2 || (argc > 3 && !saved_app) || !pid || *end) {
        std::fputs("Usage: voice-probe.exe PID [SECONDS [--saved-app]]\n", stderr);
        return 2;
    }
    const auto seconds = argc >= 3 ? std::wcstoul(argv[2], &end, 10) : 30;
    if (!seconds || seconds > 900 || (argc >= 3 && *end)) return 2;
    const HRESULT initialized = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    int result = 1;
    try {
        check(initialized, "Initialize COM");
        result = capture(pid, seconds, saved_app);
    } catch (const std::exception& error) {
        std::fprintf(stderr, "Voice unavailable: %s\n", error.what());
    }
    if (SUCCEEDED(initialized)) CoUninitialize();
    return result;
}
