import type React from 'react';
import { Activity, Cpu, Database, Zap, ShieldAlert } from 'lucide-react';
import type { AskResponse, RuntimeVersion } from '../types/chat';

interface TelemetryBarProps {
  lastMeta?: AskResponse;
  runtimeVersion?: RuntimeVersion | null;
  isReady: boolean;
  isAdmin: boolean;
}

export const TelemetryBar: React.FC<TelemetryBarProps> = ({
  lastMeta,
  runtimeVersion,
  isReady,
  isAdmin,
}) => {
  // Chỉ hiển thị thanh Telemetry kỹ thuật này cho Kỹ sư LLMOps / Admin
  if (!isAdmin) {
    return null;
  }

  return (
    <div className="bg-slate-950 text-slate-300 text-xs px-4 py-2 flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 shrink-0 select-none animate-in fade-in duration-150">
      <div className="flex items-center gap-3">
        {/* Admin Badge */}
        <div className="flex items-center gap-1 text-amber-400 font-semibold uppercase tracking-wider text-3xs bg-amber-950/60 border border-amber-800/80 px-2 py-0.5 rounded">
          <ShieldAlert className="w-3 h-3" />
          <span>LLMOps Telemetry Monitor</span>
        </div>

        {/* Status badge */}
        <div className="flex items-center gap-1.5">
          <span
            className={`w-2 h-2 rounded-full ${
              isReady ? 'bg-emerald-400 animate-pulse' : 'bg-rose-500'
            }`}
          />
          <span className="font-medium text-slate-200">
            {isReady ? 'Container: Sẵn sàng' : 'Container: Mất kết nối'}
          </span>
        </div>

        {/* Model ID */}
        {runtimeVersion?.model_version && (
          <div className="hidden sm:flex items-center gap-1 text-slate-400 border-l border-slate-800 pl-3">
            <Cpu className="w-3.5 h-3.5 text-indigo-400" />
            <span>Model:</span>
            <span className="font-mono text-slate-200 font-medium">
              {runtimeVersion.model_version.split(':').pop() || runtimeVersion.model_version}
            </span>
          </div>
        )}

        {/* Snapshot ID */}
        {runtimeVersion?.snapshot_id && (
          <div className="hidden md:flex items-center gap-1 text-slate-400 border-l border-slate-800 pl-3">
            <Database className="w-3.5 h-3.5 text-cyan-400" />
            <span>Snapshot:</span>
            <span className="font-mono text-cyan-300">
              {runtimeVersion.snapshot_id.substring(0, 10)}
            </span>
          </div>
        )}
      </div>

      {/* Latency & Token Usage from last query */}
      {lastMeta && (
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1 text-slate-400">
            <Zap className="w-3.5 h-3.5 text-amber-400" />
            <span>Độ trễ:</span>
            <span className="font-mono font-medium text-amber-300">
              {lastMeta.latency_ms >= 1000
                ? `${(lastMeta.latency_ms / 1000).toFixed(2)}s`
                : `${Math.round(lastMeta.latency_ms)}ms`}
            </span>
          </div>

          {lastMeta.token_usage && (
            <div className="hidden sm:flex items-center gap-1 text-slate-400 border-l border-slate-800 pl-3">
              <Activity className="w-3.5 h-3.5 text-emerald-400" />
              <span>Tokens:</span>
              <span className="font-mono text-slate-200">
                {lastMeta.token_usage.input + lastMeta.token_usage.output} ({lastMeta.token_usage.input} in / {lastMeta.token_usage.output} out)
              </span>
            </div>
          )}

          {lastMeta.trace_id && (
            <div className="hidden lg:flex items-center gap-1 text-slate-400 border-l border-slate-800 pl-3">
              <span>Trace ID:</span>
              <span className="font-mono text-slate-300 truncate max-w-[90px]" title={lastMeta.trace_id}>
                {lastMeta.trace_id.substring(0, 8)}...
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
