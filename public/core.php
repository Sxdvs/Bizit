<?php
declare(strict_types=1);
if (!isset($page)) { http_response_code(404); exit; }
// Prototype: storage must remain outside the public directory.
$store = getenv('BIZIT_STORAGE') ?: dirname(__DIR__).'/storage';
if (!is_dir($store) && !mkdir($store,0700,true)) { http_response_code(500); exit('Хранилище недоступно'); }
$file=$store.'/database.json';
ini_set('session.use_strict_mode','1');session_set_cookie_params(['httponly'=>true,'samesite'=>'Lax','secure'=>!empty($_SERVER['HTTPS'])&&$_SERVER['HTTPS']!=='off']);session_start();
$_SESSION['csrf']??=bin2hex(random_bytes(32));
function e(mixed $v):string{return htmlspecialchars((string)$v,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');}
function money(mixed $n):string{return number_format((float)$n,0,',',' ').' ₽';}
function go(string $path):never{header('Location: '.$path, true,303);exit;}
function roleName(string $r):string{return ['business'=>'Заказчик','it'=>'Исполнитель','operator'=>'Оператор'][$r]??'Пользователь';}
function csrf():string{return '<input type="hidden" name="csrf" value="'.e($_SESSION['csrf']).'">';}
function hid(string $n,mixed $v):string{return '<input type="hidden" name="'.e($n).'" value="'.e($v).'">';}
function flash(string $s,bool $error=false):void{$_SESSION['flash']=['text'=>$s,'error'=>$error];}
function fail(string $m):never{throw new RuntimeException($m);}
function userId():int{return (int)($_SESSION['uid']??0);}
function seed():array {
 $pass=password_hash('BizIT-demo-2026',PASSWORD_DEFAULT);
 $users=[]; foreach([[1,'Анна Волкова','business','business@bizit.demo','Вектор Ритейл','Директор по операциям'],[2,'Максим Орлов','it','it@bizit.demo','Vector Process','Автоматизация · интеграции · аналитика'],[3,'Мария Соколова','operator','operator@bizit.demo','BizIT Solutions','Куратор платформы'],[4,'Ирина Котова','it','data@bizit.demo','Data Workshop','ML · обработка документов · данные'],[5,'Алексей Смирнов','it','mentor@bizit.demo','Start + Mentor','Микропилоты · наставничество']] as $x){[$id,$name,$role,$email,$company,$skills]=$x;$users[$id]=compact('id','name','role','email','company','skills')+['password'=>$pass];}
 $projects=[];$examples=[['Автоматизация обработки накладных','Розничная торговля','Ручная обработка документов',30,15,65000,'matched',2],['Контроль качества упаковки','Производство','Контроль качества',12,5,120000,'pilot',4],['Оптимизация клиентских запросов','Услуги','Долгие ответы клиентам',20,8,45000,'new',null],['Анализ заявок поставщиков','Логистика','Ручная обработка документов',25,10,38000,'accepted',2]];foreach($examples as $i=>$a){[$title,$industry,$problem,$baseline,$target,$budget,$stage,$executor]=$a;$id=1001+$i;$p=compact('id','title','industry','problem','baseline','target','budget','stage','executor')+['owner'=>1,'description'=>'Демонстрационная задача для проверки сценария платформы.','unit'=>'минут на операцию','date'=>date('Y-m-d'),'pilot'=>null,'learning'=>[],'mentor'=>false,'micro'=>[],'tasks'=>[],'history'=>[['at'=>date('c'),'by'=>'Система','text'=>'Создан демонстрационный проект']]];if(in_array($stage,['pilot','accepted']))$p['pilot']=['budget'=>$budget,'days'=>14,'baseline'=>$baseline,'target'=>$target,'actual'=>$stage==='accepted'?$target-1:null];$projects[$id]=$p;}
 return ['users'=>$users,'projects'=>$projects,'nextUser'=>6,'nextProject'=>1005];
}
function db(callable $fn):mixed{global $file;$f=fopen($file,'c+');if(!$f)fail('Не удалось открыть хранилище');if(!flock($f,LOCK_EX)){fclose($f);fail('Не удалось заблокировать хранилище');}try{$raw=stream_get_contents($f);$d=$raw===''?seed():json_decode($raw,true,512,JSON_THROW_ON_ERROR);$r=$fn($d);$json=json_encode($d,JSON_UNESCAPED_UNICODE|JSON_PRETTY_PRINT|JSON_THROW_ON_ERROR);rewind($f);ftruncate($f,0);if(fwrite($f,$json)===false)fail('Ошибка сохранения');fflush($f);return $r;}finally{flock($f,LOCK_UN);fclose($f);}}
function canSee(array $p,array $u):bool{return $u['role']==='operator'||($u['role']==='business'&&$p['owner']===$u['id'])||($u['role']==='it'&&$p['executor']===$u['id']);}
function canBusiness(array $p,array $u):bool{return $u['role']==='business'&&$p['owner']===$u['id'];}
function canIT(array $p,array $u):bool{return $u['role']==='it'&&$p['executor']===$u['id'];}
function logEvent(array &$p,array $u,string $text):void{$p['history'][]=['at'=>date('c'),'by'=>$u['name'],'text'=>$text];}
function val(string $k,int $max=500):string{$v=trim((string)($_POST[$k]??''));if($v===''||strlen($v)>$max*4)fail('Проверьте поле: '.$k);return $v;}
function num(string $k,float $min,float $max):float{$v=filter_var($_POST[$k]??null,FILTER_VALIDATE_FLOAT);if($v===false||$v<$min||$v>$max)fail('Недопустимое числовое значение: '.$k);return $v;}
function stageName(string $s):string{return ['new'=>'Новая заявка','matched'=>'Подбор завершён','pilot'=>'Пилот','review'=>'Приёмка KPI','accepted'=>'Принято','rejected'=>'На доработке'][$s]??$s;}
function projectLink(int $id):string{return 'project.php?id='.$id;}
function requireStage(array $p,array $allowed):void{if(!in_array($p['stage'],$allowed,true))fail('Действие недоступно на текущем этапе.');}
function acceptedCount(array $d,int $uid):int{return count(array_filter($d['projects'],fn($p)=>$p['executor']===$uid&&$p['stage']==='accepted'));}
if($_SERVER['REQUEST_METHOD']==='POST'){
 $act=(string)($_POST['action']??'');$return=(string)($_POST['return']??'dashboard.php');if(!preg_match('/^(index|login|dashboard|crm|project|diagnosis|match|pilot|learn|funnel|talent|profile)\.php(?:\?id=[0-9]+)?$/D',$return))$return='dashboard.php';
 try{
 if(!hash_equals($_SESSION['csrf'],(string)($_POST['csrf']??'')))fail('Сессия устарела. Обновите страницу.');
 if($act==='logout'){$_SESSION=[];session_regenerate_id(true);go('index.php');}
 if($act==='login'||$act==='demo'){
 $email=$act==='demo'?(['business'=>'business@bizit.demo','it'=>'it@bizit.demo','operator'=>'operator@bizit.demo'][$_POST['role']??'']??''):strtolower(val('email',200));$password=$act==='demo'?'BizIT-demo-2026':(string)($_POST['password']??'');
 $u=db(function(&$d)use($email,$password){foreach($d['users'] as $x)if($x['email']===$email&&password_verify($password,$x['password']))return $x;return null;});if(!$u)fail('Неверная почта или пароль.');session_regenerate_id(true);$_SESSION['uid']=$u['id'];$_SESSION['csrf']=bin2hex(random_bytes(32));go('dashboard.php');}
 if($act==='register'){$name=val('name',100);$company=val('company',120);$email=strtolower(val('email',200));$password=(string)($_POST['password']??'');$role=$_POST['role']??'';if(!filter_var($email,FILTER_VALIDATE_EMAIL)||strlen($password)<10||strlen($password)>72||!in_array($role,['business','it'],true))fail('Нужны корректная почта, пароль 10–72 байта и роль.');$id=db(function(&$d)use($name,$company,$email,$password,$role){foreach($d['users'] as $u)if($u['email']===$email)fail('Эта почта уже зарегистрирована.');$id=$d['nextUser']++;$d['users'][$id]=compact('id','name','company','email','role')+['skills'=>'','password'=>password_hash($password,PASSWORD_DEFAULT)];return $id;});session_regenerate_id(true);$_SESSION['uid']=$id;$_SESSION['csrf']=bin2hex(random_bytes(32));go('dashboard.php');}
 $uid=userId();if(!$uid)fail('Войдите в личный кабинет.');
 $newId=db(function(&$d)use($act,$uid){$u=$d['users'][$uid]??null;if(!$u)fail('Пользователь не найден.');
 if($act==='profile'){$d['users'][$uid]['name']=val('name',100);$d['users'][$uid]['company']=val('company',120);$d['users'][$uid]['skills']=implode('',array_slice(preg_split('//u',trim((string)($_POST['skills']??'')),-1,PREG_SPLIT_NO_EMPTY)?:[],0,200));return null;}
 if($act==='create') {if($u['role']!=='business')fail('Создавать заявки может заказчик.');$baseline=num('baseline',0.01,100000000);$target=num('target',0,100000000);if($target>=$baseline)fail('Целевой KPI должен быть ниже исходного.');$id=$d['nextProject']++;$p=['id'=>$id,'title'=>val('title',120),'industry'=>val('industry',100),'problem'=>val('problem',120),'description'=>val('description',2000),'unit'=>val('unit',80),'baseline'=>$baseline,'target'=>$target,'budget'=>num('budget',1,100000000),'stage'=>'new','owner'=>$uid,'executor'=>null,'date'=>date('Y-m-d'),'pilot'=>null,'learning'=>[],'micro'=>[],'mentor'=>false,'tasks'=>[],'history'=>[]];logEvent($p,$u,'Создана заявка по результатам диагностики');$d['projects'][$id]=$p;return $id;}
 $id=(int)($_POST['id']??0);if(!isset($d['projects'][$id])||!canSee($d['projects'][$id],$u))fail('Нет доступа к проекту.');$p=&$d['projects'][$id];$biz=canBusiness($p,$u);$it=canIT($p,$u);$op=$u['role']==='operator';
 switch($act){
 case 'match':if(!$biz)fail('Подбор выполняет заказчик.');requireStage($p,['new','matched']);$x=(int)($_POST['executor']??0);if(($d['users'][$x]['role']??'')!=='it')fail('Исполнитель не найден.');$p['executor']=$x;$p['stage']='matched';logEvent($p,$u,'Выбран исполнитель: '.$d['users'][$x]['company']);break;
 case 'start':if(!$biz)fail('Согласование пилота выполняет заказчик.');requireStage($p,['matched']);$budget=num('budget',1,$p['budget']);$days=(int)num('days',1,90);$p['pilot']=['budget'=>$budget,'days'=>$days,'baseline'=>$p['baseline'],'target'=>$p['target'],'actual'=>null];$p['stage']='pilot';logEvent($p,$u,'Запущен демонстрационный пилот; бюджет условно зарезервирован');break;
 case 'measure':if(!$it)fail('Измерение отправляет назначенный исполнитель.');requireStage($p,['pilot','rejected']);$p['pilot']['actual']=num('actual',0,100000000);$p['stage']='review';logEvent($p,$u,'Передан фактический KPI: '.$p['pilot']['actual']);break;
 case 'accept':if(!$biz)fail('Приёмка доступна только заказчику.');requireStage($p,['review']);if($p['pilot']['actual']>$p['pilot']['target'])fail('Целевой KPI не достигнут. Можно отправить на доработку.');$p['stage']='accepted';logEvent($p,$u,'Результат принят; подтверждённый демо-кейс добавлен в репутацию');break;
 case 'reject':if(!$biz)fail('Приёмка доступна только заказчику.');requireStage($p,['review']);$p['stage']='rejected';logEvent($p,$u,'Пилот отправлен на доработку; условный бюджет удержан');break;
 case 'note':logEvent($p,$u,val('note',1000));break;
 case 'task':$title=val('task',150);$due=val('due',10);if(!preg_match('/^\d{4}-\d{2}-\d{2}$/D',$due))fail('Некорректная дата.');$p['tasks'][]=['id'=>bin2hex(random_bytes(6)),'title'=>$title,'due'=>$due,'done'=>false,'by'=>$u['name']];logEvent($p,$u,'Добавлена задача: '.$title);break;
 case 'toggleTask':foreach($p['tasks'] as &$t)if($t['id']===($_POST['tid']??'')){$t['done']=!$t['done'];logEvent($p,$u,($t['done']?'Выполнена задача: ':'Возобновлена задача: ').$t['title']);break;}unset($t);break;
 case 'learn':if(!$biz)fail('Учебный маршрут отмечает заказчик.');$k=$_POST['key']??'';if(!in_array($k,['data','kpi','test'],true))fail('Урок не найден.');$p['learning']=in_array($k,$p['learning'])?array_values(array_diff($p['learning'],[$k])):array_merge($p['learning'],[$k]);logEvent($p,$u,'Обновлён учебный маршрут');break;
 case 'mentor':if(!$it&&!$op)fail('Наставника подключает исполнитель или оператор.');$p['mentor']=!$p['mentor'];logEvent($p,$u,'Статус демо-наставника обновлён');break;
 case 'micro':if(!$it&&!$op)fail('Микрозадачи доступны исполнителю и оператору.');$k=$_POST['key']??'';if(!in_array($k,['brief','data','report'],true))fail('Задача не найдена.');$p['micro']=in_array($k,$p['micro'])?array_values(array_diff($p['micro'],[$k])):array_merge($p['micro'],[$k]);logEvent($p,$u,'Обновлён прогресс микропроекта');break;
 default:fail('Неизвестное действие.');}return null;});flash('Изменения сохранены.');if($newId)go('project.php?id='.$newId);go($return);
 }catch(Throwable $ex){flash($ex instanceof RuntimeException?$ex->getMessage():'Ошибка обработки запроса.',true);go($return);}
}
$D=db(fn(&$d)=>$d);$U=$D['users'][userId()]??null;$P=$U?array_values(array_filter($D['projects'],fn($p)=>canSee($p,$U))):[];
$stages=['new','matched','pilot','review','accepted','rejected'];
