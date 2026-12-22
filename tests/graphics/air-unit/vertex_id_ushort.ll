; air2nir unit case: a [[vertex_id]] argument declared ushort (RenderBox's stroke vertex function reads its
; corner as vid & 3). Its arithmetic is 16-bit; the 32-bit system value has to be narrowed to the argument type.
target datalayout = "e-p:64:64:64-i1:8:8-i8:8:8-i16:16:16-i32:32:32-i64:64:64-f32:32:32-f64:64:64-v16:16:16-v24:32:32-v32:32:32-v48:64:64-v64:64:64-v96:128:128-v128:128:128-v192:256:256-v256:256:256-v512:512:512-v1024:1024:1024-n8:16:32"
target triple = "air64_v29-apple-macosx27.2.0"

define <4 x float> @vid_corner(i16 noundef %vid) {
entry:
  %corner = and i16 %vid, 3
  %left = icmp ult i16 %corner, 2
  %x = select i1 %left, float -1.0, float 1.0
  %o = insertelement <4 x float> <float 0.0, float 0.0, float 0.0, float 1.0>, float %x, i64 0
  ret <4 x float> %o
}

!air.vertex = !{!0}
!0 = !{ptr @vid_corner, !1, !3}
!1 = !{!2}
!2 = !{!"air.position", !"air.arg_type_name", !"float4", !"air.arg_name", !"position"}
!3 = !{!4}
!4 = !{i32 0, !"air.vertex_id", !"air.arg_type_name", !"ushort", !"air.arg_name", !"vid"}
