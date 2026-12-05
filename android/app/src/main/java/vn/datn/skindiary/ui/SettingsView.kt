package vn.datn.skindiary.ui

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import vn.datn.skindiary.BuildConfig

@Composable
private fun SettingSwitch(title:String,detail:String,value:Boolean,onChange:(Boolean)->Unit) {
    Column(verticalArrangement=Arrangement.spacedBy(5.dp)) {
        Row(verticalAlignment=Alignment.CenterVertically) {
            Text(title,Modifier.weight(1f),style=MaterialTheme.typography.titleMedium)
            Switch(value,onChange,modifier=Modifier.semantics {contentDescription=title})
        }
        Text(detail,style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
fun SettingsView(
    storage:Boolean,textConsent:Boolean,reducedMotion:Boolean,demo:Boolean,
    backendUrl:String,backendToken:String,onBackendUrlChange:(String)->Unit,onBackendTokenChange:(String)->Unit,onBackendUrlSave:(String,String)->Unit,
    onStorage:(Boolean)->Unit,onText:(Boolean)->Unit,onMotion:(Boolean)->Unit,
    onDemo:(Boolean)->Unit,onClear:()->Unit,
) {
    var about by remember {mutableStateOf(false)}
    val pine=Color(0xFF25483D)
    DiaryPage {
        Surface(color=pine,contentColor=Color.White,shape=RoundedCornerShape(26.dp),border=BorderStroke(1.dp,Color.White.copy(alpha=.24f))) {
            Column(Modifier.fillMaxWidth().padding(horizontal=22.dp,vertical=24.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
                Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(9.dp)) {
                    Icon(Icons.Outlined.Shield,null,Modifier.size(21.dp),tint=Color(0xFFDCE8D9))
                    Text("BẠN LÀM CHỦ DỮ LIỆU",style=MaterialTheme.typography.labelSmall.copy(letterSpacing=1.3.sp,fontWeight=FontWeight.SemiBold),color=Color(0xFFDCE8D9))
                }
                Text("Quyền riêng tư",style=MaterialTheme.typography.headlineMedium,color=Color.White)
                Text("Ảnh và câu hỏi có quyền riêng. Chọn từng quyền theo cách bạn muốn dùng ứng dụng.",style=MaterialTheme.typography.bodyMedium,color=Color.White.copy(alpha=.86f))
                Row(horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                    PrivacyState("LƯU ẢNH",storage)
                    PrivacyState("HỎI ĐÁP",textConsent)
                }
            }
        }

        SectionLabel("QUYỀN TRUY CẬP")
        Surface(color=Color.White.copy(alpha=.82f),shape=RoundedCornerShape(22.dp),border=BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant)) {
            Column(Modifier.fillMaxWidth().padding(horizontal=18.dp,vertical=17.dp),verticalArrangement=Arrangement.spacedBy(15.dp)) {
                SettingSwitch("Đồng ý lưu dữ liệu","Gửi ảnh và ghi chú đã mã hóa tới máy chủ. Tắt lựa chọn này dừng lưu mới; lịch sử không tự bị xóa. Mất khóa hoặc gỡ app sẽ không đọc được ảnh cũ.",storage,onStorage)
                HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant.copy(alpha=.72f))
                SettingSwitch("Đồng ý gửi văn bản","Chỉ gửi câu hỏi bạn nhập tới trợ lý. Không gửi ảnh hoặc nhật ký.",textConsent,onText)
            }
        }

        SectionLabel("KẾT NỐI MÁY CHỦ")
        Surface(color=Color.White.copy(alpha=.82f),shape=RoundedCornerShape(22.dp),border=BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant)) {
            Column(Modifier.fillMaxWidth().padding(horizontal=18.dp,vertical=17.dp),verticalArrangement=Arrangement.spacedBy(10.dp)) {
                Text("Địa chỉ backend",style=MaterialTheme.typography.titleMedium)
                OutlinedTextField(
                    value=backendUrl,
                    onValueChange=onBackendUrlChange,
                    modifier=Modifier.fillMaxWidth(),
                    singleLine=true,
                    label={Text("URL máy chủ")},
                    placeholder={Text("https://…trycloudflare.com")},
                    supportingText={Text("Dùng URL HTTPS của Cloudflare Tunnel khi truy cập ngoài mạng nhà.")},
                    keyboardOptions=androidx.compose.foundation.text.KeyboardOptions(keyboardType=androidx.compose.ui.text.input.KeyboardType.Uri,imeAction=androidx.compose.ui.text.input.ImeAction.Done),
                )
                OutlinedTextField(
                    value=backendToken,
                    onValueChange=onBackendTokenChange,
                    modifier=Modifier.fillMaxWidth(),
                    singleLine=true,
                    label={Text("Khóa truy cập tunnel")},
                    visualTransformation=androidx.compose.ui.text.input.PasswordVisualTransformation(),
                    supportingText={Text("Khóa tại server/infra/runtime/cloudflare-api-token.txt; app mã hóa khóa bằng Android Keystore khi lưu.")},
                )
                Button(onClick={onBackendUrlSave(backendUrl,backendToken)},modifier=Modifier.fillMaxWidth()) {
                    Icon(Icons.Outlined.Cloud,null);Spacer(Modifier.width(8.dp));Text("Lưu địa chỉ máy chủ")
                }
            }
        }

        Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)) {
            Icon(Icons.Outlined.Tune,null,tint=MaterialTheme.colorScheme.primary)
            SectionLabel("TRẢI NGHIỆM")
        }
        Surface(color=Color(0xFFECEFE7),shape=RoundedCornerShape(20.dp),border=BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant)) {
            Column(Modifier.fillMaxWidth().padding(18.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
                SettingSwitch("Giảm chuyển động","Bỏ các hiệu ứng chuyển cảnh bổ sung.",reducedMotion,onMotion)
            }
        }

        Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)) {
            Icon(Icons.Outlined.Storage,null,tint=MaterialTheme.colorScheme.primary)
            SectionLabel("DỮ LIỆU TRÊN THIẾT BỊ")
        }
        Surface(color=Color(0xFFFFF4F0),shape=RoundedCornerShape(20.dp),border=BorderStroke(1.dp,Color(0xFFEBD5CD))) {
            Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick=onClear,modifier=Modifier.fillMaxWidth(),colors=ButtonDefaults.outlinedButtonColors(contentColor=Color(0xFF9F4736))) {
                    Icon(Icons.Outlined.DeleteOutline,null);Spacer(Modifier.width(8.dp));Text("Xóa toàn bộ dữ liệu")
                }
                Text("Ứng dụng sẽ hỏi lại trước khi xóa.",style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }

        Surface(color=Color.White.copy(alpha=.70f),shape=RoundedCornerShape(18.dp),border=BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant),modifier=Modifier.animateContentSize()) {
            Column(Modifier.fillMaxWidth().padding(horizontal=12.dp,vertical=4.dp)) {
                TextButton(onClick={about=!about},modifier=Modifier.fillMaxWidth()) {
                    Text("Giới thiệu & thử nghiệm",Modifier.weight(1f));Icon(if(about)Icons.Outlined.ExpandLess else Icons.Outlined.ExpandMore,null)
                }
                if(about) Column(Modifier.fillMaxWidth().padding(horizontal=10.dp,vertical=10.dp),verticalArrangement=Arrangement.spacedBy(10.dp)) {
                    SettingSwitch("Chế độ mô phỏng","Dữ liệu mẫu để thử luồng; ảnh thật luôn tách biệt.",demo,onDemo)
                    Text("Phiên bản ${BuildConfig.VERSION_NAME} · Phân tích bệnh chưa khả dụng",style=MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
}

@Composable
private fun PrivacyState(label:String,enabled:Boolean) {
    Surface(color=Color.White.copy(alpha=.13f),shape=RoundedCornerShape(99.dp),border=BorderStroke(1.dp,Color.White.copy(alpha=.24f))) {
        Row(Modifier.padding(horizontal=11.dp,vertical=7.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(6.dp)) {
            Icon(if(enabled)Icons.Outlined.CheckCircle else Icons.Outlined.RadioButtonUnchecked,null,Modifier.size(15.dp),tint=Color.White)
            Text("$label · ${if(enabled)"BẬT" else "TẮT"}",style=MaterialTheme.typography.labelSmall,color=Color.White)
        }
    }
}
