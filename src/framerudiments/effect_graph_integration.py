"""Compositor-to-effect-graph integration and source isolation.

The graph's source IDs refer to *isolated* surfaces. An absent-but-valid
source (for example, an inactive lyric-art or empty sprite layer) is transparent;
invalid names fail before frame rendering. Never mutate provider images.
"""
from __future__ import annotations

from collections.abc import Mapping

from PIL import Image

from .raster_locked_zoom import FullScreenCadence
from .raster_lod_fade import DEFAULT_DEPTH_STEP, RegionalDepthHistory, VisibleDepthHistory


def validate_graph_sources(graph, available_elements, *, extra_sources=()):
    """Fail at compositor construction, before expensive frame evaluation."""
    if graph is None:
        return
    unknown = graph.source_ids - (set(available_elements) | {'frame'} | set(extra_sources))
    if unknown:
        raise ValueError(f"Unknown effect graph source: {', '.join(sorted(unknown))}")


def create_gpu_backend(mode='cpu', *, report=None):
    """Explicit opt-in, with optional retained context/fallback diagnostics.

    Existing callers need not pass a report. Discovery itself never calls this
    factory; only callers explicitly asking to open a GPU backend do so.
    """
    if report is not None:
        if not isinstance(report, dict):
            raise ValueError('GPU initialization report must be a dictionary')
        report.clear()
    if mode not in {'cpu', 'gpu', 'auto'}:
        raise ValueError('effect_graph_backend must be cpu, gpu or auto')
    if report is not None:
        report.update(mode=mode, state='not_attempted', fallback_reason=None)
    if mode == 'cpu':
        if report is not None:
            report['state'] = 'cpu_requested'
        return None
    from .effect_graph_gpu import GLMatteBackend
    try:
        backend = GLMatteBackend()
    except (RuntimeError, ImportError) as exc:
        if report is not None:
            report.update(state='unavailable', fallback_reason=str(exc), error_type=type(exc).__name__)
        if mode == 'gpu':
            raise
        return None
    if report is not None:
        report['state'] = 'attached'
    return backend


def evaluate_effect_graph(graph, controls, context, frame, surfaces: Mapping[str, Image.Image],
                          *, gpu_backend=None, gpu_strict=False, vision_sources=None, context_at=None,
                          encoded_frame_stride=1, sampled_frame_count=None):
    """Resolve a frame without transferring ownership of any input surface."""
    if graph is None:
        return frame
    graph._style_render_report = {}
    if frame.mode != 'RGBA':
        raise ValueError('Effect graph requires a composited RGBA frame')
    sources = {'frame': frame, **surfaces}
    # An M11 native subframe has a higher temporary render FPS. Its model
    # prediction is defined on the encoded-frame clock, not the subframe index.
    # The explicit preview quality is copied only into private preview views.
    vision_frame, vision_quality = None, None
    if vision_sources is not None:
        if context is None:
            raise ValueError('Vision sources require an encoded-frame context')
        factor = getattr(getattr(vision_sources, 'project', None), '_time_sampling_factor', 1)
        if type(factor) is not int or factor < 1:
            raise ValueError('Invalid native temporal prediction sample factor')
        vision_frame = context.frame // factor
        vision_quality = getattr(getattr(vision_sources, 'project', None), '_vision_preview_quality', None)
    for source_id in graph.source_ids:
        if source_id.startswith('vision:'):
            if vision_sources is None or source_id not in vision_sources.source_ids:
                raise ValueError(f'Unknown vision graph source: {source_id}')
            sources[source_id] = (vision_sources.source(source_id, vision_frame)
                                  if vision_quality is None else
                                  vision_sources.source(source_id, vision_frame, quality=vision_quality))
            continue
        # Valid source IDs may legitimately have no ink on this frame. Keep
        # the source identity and its transparent alpha rather than raising.
        if source_id not in sources:
            sources[source_id] = Image.new('RGBA', frame.size)
    if vision_sources is not None and getattr(vision_sources, 'element_masks', None):
        # M14.3 masks affect only declared isolated graph inputs. They do NOT
        # retrospectively remove pixels already present in `frame`.
        sources = (vision_sources.mask_elements(sources, vision_frame)
                   if vision_quality is None else
                   vision_sources.mask_elements(sources, vision_frame, quality=vision_quality))
    values = controls.values(context, graph) if controls is not None else {}
    # Evaluate camera poses, not historical or future pixels. All
    # cameras in the sample share these resolved controls. A temporal
    # supersampling stride keeps the duration in encoded frames.
    history_configs = {}

    def earlier_zoom(node_id, index, *, retain):
        if index < 0:
            return 0.0
        sample = history_configs.get(index)
        if sample is None:
            earlier_context = context_at(index)
            earlier_values = controls.values(earlier_context, graph) if controls is not None else {}
            sample = graph._resolved_configs(earlier_values, earlier_context)
            if retain:
                history_configs[index] = sample
        old = sample.get(node_id, graph.nodes[node_id].config)
        return old.get('field_camera_zoom', 1)

    def lod_history(node_id, count):
        if type(encoded_frame_stride) is not int or encoded_frame_stride < 1:
            raise ValueError("Invalid encoded frame stride for RasterMoves LOD fade")
        for offset in range(1, count + 1):
            yield earlier_zoom(node_id, context.frame - offset * encoded_frame_stride, retain=True)

    def lod_feedback(node_id, native, frames, current_zoom, view_extent=None, region=None, *, depth_step=DEFAULT_DEPTH_STEP):
        frame, phase = divmod(context.frame, encoded_frame_stride)
        key = node_id, native, frames, encoded_frame_stride, phase, view_extent, region, depth_step
        trace = graph.raster_lod_lineages.get(key)
        if trace is None:
            trace = (RegionalDepthHistory(native, frames, view_extent, region, depth_step=depth_step) if region
                     else VisibleDepthHistory(native, frames, depth_step=depth_step))
            graph.raster_lod_lineages[key] = trace
        # Keep only the trace's small rolling window when seeking cold.
        def zoom_at(i):
            return current_zoom if i == frame else earlier_zoom(
                node_id, i * encoded_frame_stride + phase, retain=False)
        return trace.advance(frame, zoom_at, current_zoom) if region else trace.advance(frame, zoom_at)

    def lod_exact(node_id, first, step, current_zoom):
        if type(encoded_frame_stride) is not int or encoded_frame_stride < 1:
            raise ValueError("Invalid encoded frame stride for RasterMoves exact zoom")
        frame, phase = divmod(context.frame, encoded_frame_stride)
        last = (sampled_frame_count - 1 - phase) // encoded_frame_stride
        key = "exact", node_id, first, step, encoded_frame_stride, phase, last
        trace = graph.raster_lod_lineages.get(key)
        if trace is None:
            trace = FullScreenCadence(first, step, last)
            graph.raster_lod_lineages[key] = trace

        def zoom_at(i):
            return current_zoom if i == frame else earlier_zoom(
                node_id, i * encoded_frame_stride + phase, retain=False)
        return trace.sample(frame, zoom_at)

    render_options = ({'lod_history': lod_history, 'lod_feedback': lod_feedback}
                      if context_at is not None and context is not None else {})
    if render_options and sampled_frame_count is not None:
        if type(sampled_frame_count) is not int or sampled_frame_count < 1:
            raise ValueError("Invalid sampled frame count for RasterMoves exact zoom")
        render_options["lod_exact"] = lod_exact
    if getattr(graph, 'layer_style_ids', ()):
        report = {}
        result = graph.render(sources, parameter_values=values, context=context,
                              gpu_backend=gpu_backend, gpu_strict=gpu_strict, style_report=report, **render_options)
        graph._style_render_report = report
        return result
    return graph.render(sources, parameter_values=values, context=context,
                        gpu_backend=gpu_backend, gpu_strict=gpu_strict, **render_options)


def compositor_style_report(compositor):
    """Last evaluated style sample, including the high-fps sampling compositor.

    This accessor never renders, unions shutter samples or asserts a whole
    project succeeded. At temporal sample counts >1, graph-local bounds belong
    to the last completed subframe, whose original clock values are retained.
    """
    owner = compositor
    quality = getattr(compositor, 'output_quality', None)
    virtual = getattr(compositor, '_temporal_virtual', None)
    if virtual is not None and getattr(quality, 'time_samples', 1) > 1:
        owner = virtual
    graph = getattr(owner, 'effect_graph', None)
    report = graph.style_render_report() if graph is not None else {}
    if report:
        report['sampling'] = {
            'owner': 'temporal_virtual' if owner is not compositor else 'compositor',
            'sample_fps': getattr(getattr(owner, 'project', None), 'fps', None),
            'encoded_fps': getattr(getattr(compositor, 'project', None), 'fps', None),
            'complete_shutter_bounds': False,
        }
    return report
