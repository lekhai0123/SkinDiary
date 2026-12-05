package vn.datn.skindiary.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import vn.datn.skindiary.data.JournalScan

val BodySites=listOf("Đầu / mặt","Thân trước","Lưng","Tay trái","Tay phải","Chân trái","Chân phải","Khác")

@Composable fun LocalPhoto(bitmap:Bitmap,label:String,modifier:Modifier=Modifier) {
    Surface(shape=RoundedCornerShape(24.dp),color=MaterialTheme.colorScheme.surfaceVariant) {
        Image(bitmap.asImageBitmap(),label,modifier.fillMaxWidth().heightIn(min=100.dp,max=360.dp),contentScale=ContentScale.Fit)
    }
}

@Composable fun ObservationDialog(existing:List<JournalScan>,selectedLesion:String?,onDismiss:()->Unit,onSave:(String,String,String,String?)->Unit,saving:Boolean=false) {
    var name by remember { mutableStateOf(existing.firstOrNull {it.lesionId==selectedLesion}?.name?:"") }
    var site by remember { mutableStateOf(existing.firstOrNull {it.lesionId==selectedLesion}?.site?:"Thân trước") }
    var note by remember { mutableStateOf("") }
    var lesion by remember { mutableStateOf(selectedLesion) }
    var siteMenu by remember {mutableStateOf(false)}
    var lesionMenu by remember {mutableStateOf(false)}
    AlertDialog(onDismissRequest={if(!saving)onDismiss()},title={Text("Lưu vào nhật ký")},text={
        Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(12.dp)) {
            Text("Ảnh và ghi chú được mã hóa trước khi lưu.",style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
            if(existing.isNotEmpty()) Box {
                OutlinedButton(onClick={lesionMenu=true},enabled=!saving,modifier=Modifier.fillMaxWidth()) {Text(existing.firstOrNull {it.lesionId==lesion}?.name?:"Tạo vùng theo dõi mới",Modifier.weight(1f));Icon(Icons.Outlined.ExpandMore,null)}
                DropdownMenu(expanded=lesionMenu,onDismissRequest={lesionMenu=false}) {
                    DropdownMenuItem(text={Text("Tạo vùng theo dõi mới")},onClick={lesion=null;name="";lesionMenu=false})
                    existing.distinctBy {it.lesionId}.forEach {previous -> DropdownMenuItem(text={Text(previous.name)},onClick={lesion=previous.lesionId;name=previous.name;site=previous.site;lesionMenu=false})}
                }
            }
            OutlinedTextField(value=name,onValueChange={name=it.take(100)},label={Text("Tên vùng theo dõi")},supportingText={Text(if(lesion==null)"Ví dụ: Nốt gần cổ tay. Bạn tự đặt tên để nhận ra vùng này." else "Đang thêm ảnh vào vùng đã chọn.")},enabled=!saving,readOnly=lesion!=null,singleLine=true,modifier=Modifier.fillMaxWidth())
            Box {
                OutlinedButton(onClick={siteMenu=true},enabled=!saving&&lesion==null,modifier=Modifier.fillMaxWidth()) {Icon(Icons.Outlined.AccessibilityNew,null,Modifier.size(20.dp));Spacer(Modifier.width(8.dp));Text("Vị trí: $site",Modifier.weight(1f));Icon(Icons.Outlined.ExpandMore,null)}
                DropdownMenu(expanded=siteMenu,onDismissRequest={siteMenu=false}) {BodySites.forEach {region -> DropdownMenuItem(text={Text(region)},onClick={site=region;siteMenu=false})}}
            }
            OutlinedTextField(value=note,onValueChange={note=it.take(2000)},label={Text("Ghi chú (không bắt buộc)")},enabled=!saving,maxLines=3,modifier=Modifier.fillMaxWidth())
        }
    },confirmButton={TextButton(enabled=name.isNotBlank()&&!saving,onClick={onSave(name,site,note,lesion)}) {Text(if(saving)"Đang lưu…" else "Lưu")}},dismissButton={TextButton(enabled=!saving,onClick=onDismiss) {Text("Hủy")}})
}

