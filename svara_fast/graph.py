"""Build compact Qwen3 step graphs for the talker and the code predictor from the released ONNX files."""
from pathlib import Path
import re

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

from svara_fast import nbits

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "models" / "svara-turbo-quants" / "onnx"
PREDICTOR_LAYERS, STEPS = 5, 15
KINDS = {"qkv": "attn/qkv_proj", "o": "attn/o_proj", "gu": "mlp/gate_up_proj", "down": "mlp/down_proj"}
PREDICTOR_NAMES = {"qkv": "wqkv", "o": "wo", "gu": "wgu", "down": "wd"}


def _attrs(node):
    return {a.name: helper.get_attribute_value(a) for a in node.attribute}


class Release:
    """The released graph with its weights available as float arrays."""

    def __init__(self, path):
        self.model = onnx.load(path)
        self.init = {i.name: i for i in self.model.graph.initializer}

    def array(self, name):
        return numpy_helper.to_array(self.init[name])

    def packed(self, node):
        """The weight exactly as released: (data, scales, zero_points, bits, block)."""
        a = _attrs(node)
        data, scales = self.array(node.input[1]), self.array(node.input[2])
        if len(node.input) > 3 and node.input[3]:
            zp = self.array(node.input[3])
        else:
            level = np.full(data.shape[:2], 1 << (a["bits"] - 1), np.uint8)
            zp = nbits.pack_zero_points(level, a["bits"])
        return data, scales, zp, a["bits"], a["block_size"]


def floats(packed):
    data, scales, zp, bits, block = packed
    return nbits.unpack(data, scales, zp, bits, block, data.shape[1] * block)


def talker_weights(rel):
    out = {}
    for n in rel.model.graph.node:
        g = re.match(r"/model/layers\.(\d+)/(\w+/\w+)/MatMul", n.name)
        if n.op_type == "MatMulNBits" and g:
            kind = next(k for k, v in KINDS.items() if v == g.group(2))
            out[int(g.group(1)), kind] = rel.packed(n)
        elif n.name.startswith("/lm_head"):
            head = rel.packed(n)
    return out, head


def predictor_weights(rel):
    by_name = {n.input[1]: n for n in rel.model.graph.node if n.op_type == "MatMulNBits"}
    W = {(i, k): rel.packed(by_name[f"{p}.{i}__T_Q8"]) for i in range(PREDICTOR_LAYERS)
         for k, p in PREDICTOR_NAMES.items()}
    heads = [rel.packed(by_name[f"heads.{i}__T_Q8"]) for i in range(STEPS)]
    norms = {}
    for i in range(PREDICTOR_LAYERS):
        qk = rel.array(f"qkn.{i}")
        norms.update({(i, "in"): rel.array(f"ln1.{i}"), (i, "post"): rel.array(f"ln2.{i}"),
                      (i, "q"): qk[0], (i, "k"): qk[16]})
    norms["final"] = rel.array("norm_w")
    return W, heads, norms


def weight_node(name, x, y, packed, inits):
    data, scales, zp, bits, block = packed
    names = [f"{name}.q", f"{name}.s", f"{name}.z"]
    inits += [numpy_helper.from_array(np.ascontiguousarray(a), n) for a, n in zip((data, scales, zp), names)]
    return helper.make_node("MatMulNBits", [x, *names], [y], name=name, domain="com.microsoft",
                            K=data.shape[1] * block, N=data.shape[0], bits=bits, block_size=block, accuracy_level=4)


def head_switch(heads, lo, hi):
    """Subgraph computing logits with heads[head], for head in [lo, hi). Only the chosen branch runs."""
    out = helper.make_tensor_value_info(f"logits.{lo}.{hi}", TensorProto.FLOAT, None)
    inits = []
    if hi - lo == 1:
        nodes = [weight_node(f"head.{lo}", "last_hidden", out.name, heads[lo], inits)]
    else:
        mid = (lo + hi) // 2
        inits.append(numpy_helper.from_array(np.array(mid, np.int64), f"mid.{lo}.{hi}"))
        nodes = [helper.make_node("Less", ["head", f"mid.{lo}.{hi}"], [f"low.{lo}.{hi}"]),
                 helper.make_node("If", [f"low.{lo}.{hi}"], [out.name], then_branch=head_switch(heads, lo, mid),
                                  else_branch=head_switch(heads, mid, hi))]
    return helper.make_graph(nodes, f"heads.{lo}.{hi}", [], [out], inits)


def build(template, dst, layers, weights, heads, norms=None, extra_outputs=()):
    """Copy the template's first `layers` decoder layers with new weights.

    Outputs: last_hidden [1, H], logits [1, V] of the last position, and the KV cache (updated in place).
    heads: logit heads; with more than one, the int64 input `head` picks which one runs.
    norms: replacement norm weights (None keeps the template's)."""
    g = template.model.graph
    last = f"/model/layers.{layers - 1}"
    nodes, inits, keep = [], [], set()
    for n in g.node:
        i = re.search(r"/layers\.(\d+)/", n.name)
        final = "final_norm" in n.name
        if n.name.startswith("/lm_head") or (i and not final and int(i.group(1)) >= layers):
            continue
        n = onnx.NodeProto.FromString(n.SerializeToString())
        if final:
            n.input[0] = f"{last}/post_attention_layernorm/output_3"
            n.input[1] = f"{last}/mlp/down_proj/MatMul/output_0"
        if n.op_type == "MatMulNBits":
            layer = int(i.group(1))
            kind = next(k for k, v in KINDS.items() if v in n.name)
            n = weight_node(f"L{layer}.{kind}", n.input[0], n.output[0], weights[layer, kind], inits)
        elif norms is not None and "LayerNorm" in n.op_type:
            key = "final" if final else (int(i.group(1)), {"input_layernorm": "in", "post_attention_layernorm": "post",
                                                           "q_norm": "q", "k_norm": "k"}[n.name.split("/")[-2]])
            slot = 1 if n.op_type == "SimplifiedLayerNormalization" else 2
            n.input[slot] = f"norm.{key}"
            inits.append(numpy_helper.from_array(norms[key], n.input[slot]))
        nodes.append(n)
        keep.update(n.input)
    have = {i.name for i in inits}
    inits.append(numpy_helper.from_array(np.array(-1, np.int64), "minus_one"))
    nodes.append(helper.make_node("Gather", ["hidden_states", "minus_one"], ["last_hidden"], axis=1))
    inputs = [i for i in g.input if i.name in keep]
    if len(heads) == 1:
        nodes.append(weight_node("head", "last_hidden", "logits", heads[0], inits))
    else:
        inputs.append(helper.make_tensor_value_info("head", TensorProto.INT64, []))
        sub = head_switch(heads, 0, len(heads))
        inits += list(sub.initializer)
        nodes += list(sub.node)
        nodes[-1].output[0] = "logits"
    inits += [i for name, i in template.init.items() if name in keep and name not in have]
    made = {o for n in nodes for o in n.output}
    outputs = [o for o in g.output if o.name in made and o.name.startswith("present")]
    outputs += [helper.make_tensor_value_info(o, TensorProto.FLOAT, None)
                for o in ("last_hidden", "logits", *extra_outputs)]
    graph = helper.make_graph(nodes, "svara", inputs, outputs, inits)
    save(helper.make_model(graph, opset_imports=template.model.opset_import, ir_version=template.model.ir_version), dst)


def save(model, dst):
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.with_name(dst.name + ".data").unlink(missing_ok=True)
    onnx.save(model, dst, save_as_external_data=True, all_tensors_to_one_file=True, location=dst.name + ".data",
              size_threshold=1024)
