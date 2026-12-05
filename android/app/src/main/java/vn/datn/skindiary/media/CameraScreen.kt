package vn.datn.skindiary.media

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Matrix
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.*
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner

@Composable
fun CameraScreen(onPhoto:(Bitmap)->Unit,onPick:()->Unit) {
    val context=LocalContext.current
    val owner=LocalLifecycleOwner.current
    var granted by remember { mutableStateOf(ContextCompat.checkSelfPermission(context,Manifest.permission.CAMERA)==PackageManager.PERMISSION_GRANTED) }
    val request=rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted=it }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var ready by remember { mutableStateOf(false) }
    var camera by remember { mutableStateOf<Camera?>(null) }
    val view=remember { PreviewView(context).apply { implementationMode=PreviewView.ImplementationMode.COMPATIBLE; scaleType=PreviewView.ScaleType.FIT_CENTER } }
    val capture=remember { ImageCapture.Builder().setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY).build() }
    DisposableEffect(granted,owner) {
        var disposed=false
        var provider:ProcessCameraProvider?=null
        val preview=Preview.Builder().build().apply { setSurfaceProvider(view.surfaceProvider) }
        if(granted) {
            val future=ProcessCameraProvider.getInstance(context)
            future.addListener({
                if(!disposed) runCatching {
                    provider=future.get()
                    capture.targetRotation=view.display?.rotation?:android.view.Surface.ROTATION_0
                    camera=provider!!.bindToLifecycle(owner,CameraSelector.DEFAULT_BACK_CAMERA,preview,capture)
                    ready=true
                }.onFailure { error="Không mở được camera. Bạn có thể chọn ảnh có sẵn." }
            },ContextCompat.getMainExecutor(context))
        }
        onDispose { disposed=true; ready=false; camera=null; provider?.unbind(preview,capture) }
    }
    CompositionLocalProvider(LocalContentColor provides Color.White) {
    Column(Modifier.fillMaxSize().background(Color(0xFF182925)).padding(horizontal=20.dp,vertical=14.dp),horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(12.dp)) {
    Text("Chụp một vùng da",style=MaterialTheme.typography.titleLarge)
    Surface(color=Color.White.copy(alpha=.12f),shape=RoundedCornerShape(99.dp),border=BorderStroke(1.dp,Color.White.copy(alpha=.18f))) {
        Text("Đủ sáng · Giữ máy ổn định · Chạm để lấy nét",Modifier.padding(horizontal=14.dp,vertical=9.dp),style=MaterialTheme.typography.bodySmall,color=Color(0xFFF0F3EE))
    }
    if(granted) {
        Box(Modifier.fillMaxWidth().weight(1f).clip(RoundedCornerShape(28.dp)).background(Color(0xFF0E1714)).border(1.dp,Color.White.copy(alpha=.28f),RoundedCornerShape(28.dp))) {
            AndroidView(factory={view},modifier=Modifier.fillMaxSize().clip(RoundedCornerShape(28.dp)),update={preview ->
                preview.contentDescription="Khung ngắm camera. Chạm để lấy nét."
                preview.setOnClickListener {
                    val point=preview.meteringPointFactory.createPoint(preview.width/2f,preview.height/2f)
                    camera?.cameraControl?.startFocusAndMetering(FocusMeteringAction.Builder(point).build())
                }
                preview.setOnTouchListener { _,event ->
                    if(event.action==android.view.MotionEvent.ACTION_UP) {
                        // Expose the focus surface as an accessibility click, then preserve
                        // the user's precise tap location for the actual focus request.
                        preview.performClick()
                        val point=preview.meteringPointFactory.createPoint(event.x,event.y)
                        camera?.cameraControl?.startFocusAndMetering(FocusMeteringAction.Builder(point).build())
                    }
                    true
                }
            })
            Surface(color=Color.Transparent,border=BorderStroke(1.dp,Color.White.copy(alpha=.6f)),shape=RoundedCornerShape(24.dp),modifier=Modifier.align(Alignment.Center).fillMaxWidth(.72f).aspectRatio(1f)) {}
        }
        Button(enabled=ready&&!busy,onClick={
            busy=true
            capture.takePicture(ContextCompat.getMainExecutor(context),object:ImageCapture.OnImageCapturedCallback() {
                override fun onCaptureSuccess(image:ImageProxy) {
                    try {
                        val source=image.toBitmap()
                        val matrix=Matrix().apply { postRotate(image.imageInfo.rotationDegrees.toFloat()) }
                        onPhoto(Images.bounded(Bitmap.createBitmap(source,0,0,source.width,source.height,matrix,true)))
                    } catch(_:Exception) { error="Không xử lý được ảnh. Hãy thử lại." }
                    finally { image.close(); busy=false }
                }
                override fun onError(exception:ImageCaptureException) { busy=false; error="Chụp ảnh thất bại. Hãy thử lại." }
            })
        },modifier=Modifier.size(88.dp),shape=CircleShape,colors=ButtonDefaults.buttonColors(containerColor=Color(0xFFF5F4EC),contentColor=Color(0xFF245F59)),contentPadding=PaddingValues(8.dp),border=BorderStroke(4.dp,Color(0xFFA8BEB0))) { Text(if(busy) "Đang chụp…" else "Chụp ảnh",style=MaterialTheme.typography.labelLarge) }
    } else {
        Text("Cần quyền camera để chụp; bạn vẫn có thể chọn ảnh mà không cấp quyền này.")
        Button(onClick={request.launch(Manifest.permission.CAMERA)},modifier=Modifier.fillMaxWidth()) { Text("Cho phép dùng camera") }
        Spacer(Modifier.weight(1f))
    }
    error?.let { Text(it,color=MaterialTheme.colorScheme.error) }
    TextButton(onClick=onPick,enabled=!busy,colors=ButtonDefaults.textButtonColors(contentColor=Color.White)) { Text("Chọn ảnh có sẵn") }
    }
    }
}
