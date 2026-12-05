package vn.datn.skindiary.ui

import android.graphics.Bitmap
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import vn.datn.skindiary.model.LocalModel
import vn.datn.skindiary.model.PhotoPrediction
import java.util.Locale

@Composable fun PhotoPredictionView(photo:Bitmap,onAsk:(String)->Unit) {
    val context=LocalContext.current
    var prediction by remember(photo) {mutableStateOf<PhotoPrediction?>(null)}
    var error by remember(photo) {mutableStateOf<String?>(null)}
    var attempt by remember(photo) {mutableIntStateOf(0)}
    var started by remember(photo) {mutableStateOf(false)}
    var busy by remember(photo) {mutableStateOf(false)}
    LaunchedEffect(photo,attempt) {
        if(!started)return@LaunchedEffect
        busy=true;prediction=null;error=null
        try {prediction=withContext(Dispatchers.Default) {LocalModel(context).use {it.classify(photo)}}}
        catch(e:Exception){error="Không phân tích được ảnh. Chọn ảnh khác hoặc thử lại."}
        finally {busy=false}
    }
    Column(verticalArrangement=Arrangement.spacedBy(12.dp),modifier=Modifier.testTag("photo-prediction")) {
        SectionLabel("PHÂN LOẠI ẢNH · THỬ NGHIỆM")
        Text("Mô hình chạy trên điện thoại; ảnh không gửi tới trợ lý.",style=MaterialTheme.typography.bodySmall)
        Button(onClick={started=true;attempt++},enabled=!busy,modifier=Modifier.fillMaxWidth().testTag("analyze-photo")) {Text(if(busy)"Đang phân tích ảnh…" else if(prediction!=null)"Phân tích lại" else "Dự đoán lớp từ ảnh")}
        if(busy)LinearProgressIndicator(Modifier.fillMaxWidth())
        error?.let {Text(it,color=MaterialTheme.colorScheme.error)}
        prediction?.let {p ->
            if(p.outsideScope) {
                Text("Ảnh chưa đủ căn cứ để phân loại",style=MaterialTheme.typography.titleMedium)
                Text("Điểm ngoài phạm vi vượt điều kiện thử nghiệm. Hãy chọn ảnh vùng da rõ, đủ sáng và chụp gần hơn.")
            } else {
                Text("3 lớp mô hình đề xuất",style=MaterialTheme.typography.titleMedium)
                p.top.forEachIndexed {i,c ->
                    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(12.dp)) {
                        Text("${i+1}",style=MaterialTheme.typography.titleMedium)
                        Text(c.label,Modifier.weight(1f),style=MaterialTheme.typography.bodyLarge)
                        Text(String.format(Locale.US,"%.1f%%",c.score*100),style=MaterialTheme.typography.titleMedium)
                    }
                    LinearProgressIndicator(progress={c.score.toFloat()},modifier=Modifier.fillMaxWidth())
                }
                OutlinedButton(onClick={onAsk("${p.top.first().label} là gì và có những biểu hiện nào?")},modifier=Modifier.fillMaxWidth()) {Text("Hỏi thêm về lớp được đề xuất")}
            }
            Text("EfficientNet-B0 · 31 lớp · ${p.elapsedMs} ms",style=MaterialTheme.typography.bodySmall)
            Text("Điểm mô hình không phải xác suất mắc bệnh. Ngưỡng lấy từ nghiên cứu trên test_clean, chưa kiểm định độc lập. Kết quả không xác nhận chẩn đoán.",style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
