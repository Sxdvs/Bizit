<?php
if (!isset($page)) { http_response_code(404); exit; }
require __DIR__.'/core.php';
$pages=['index'=>'Главная','dashboard'=>'Личный кабинет','crm'=>'CRM','project'=>'Карточка проекта','diagnosis'=>'Диагностика','pilot'=>'Пилот','learn'=>'Обучение','funnel'=>'Воронка для ЛПР','match'=>'Подбор исполнителя','talent'=>'Молодые специалисты','profile'=>'Мой профиль','login'=>'Вход'];
$icons=['dashboard'=>'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z','crm'=>'M3 4h18v16H3z M8 4v16 M15 4v16 M3 9h5 M8 13h7 M15 8h6','diagnosis'=>'M4 5h16v13H9l-5 4V5Z M8 10h8 M8 14h5','pilot'=>'M12 3 21 7v5c0 5-4 8-9 10-5-2-9-5-9-10V7l9-4Z M8 12l3 3 5-5','learn'=>'M3 5c4-1 6 0 9 2 3-2 5-3 9-2v14c-4-1-6 0-9 2-3-2-5-3-9-2V5Z M12 7v14','funnel'=>'M3 4h18l-7 8v7l-4 2v-9L3 4Z M6 7h12','match'=>'M8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z M16 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z M2 20v-3c0-3 3-4 6-4s6 1 6 4v3 M15 14c4 0 7 1 7 4v2','talent'=>'M12 3 2 8l10 5 10-5-10-5Z M6 10v6c3 3 9 3 12 0v-6 M22 8v8','profile'=>'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z M4 21v-2a8 8 0 0 1 16 0v2'];
$modules = [
    'diagnosis' => 'Сформулируйте задачу, задайте KPI и бюджет.',
    'pilot' => 'Согласуйте пилот и оцените его результат.',
    'learn' => 'Подготовьте данные и измерьте результат.',
    'funnel' => 'Посчитайте конверсию от посещения до пилота.',
    'match' => 'Сравните исполнителей по опыту и завершённым пилотам.',
    'talent' => 'Выполняйте микрозадачи и отмечайте прогресс.',
];
function icon(string $k):string{global $icons;return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'.e($icons[$k]??'M4 4h16v16H4z').'"/></svg>';}
function linkbtn(string $url,string $label,string $style='gold'):string{return '<a class="btn '.e($style).'" href="'.e($url).'">'.e($label).'</a>';}
function formStart(string $act,string $ret,?int $id=null,string $class='fields'):string{return '<form method="post" class="'.e($class).'">'.csrf().hid('action',$act).hid('return',$ret).($id?hid('id',$id):'');}
function actionBtn(string $act,string $ret,int $id,string $label,string $style='gold',array $extra=[]):string{$s=formStart($act,$ret,$id,'plainform');foreach($extra as $k=>$v)$s.=hid($k,$v);return $s.'<button class="btn '.e($style).'" type="submit">'.e($label).'</button></form>';}
function field(string $label,string $name,string $value='',string $type='text',string $attrs='required'):string{return '<label>'.e($label).'<input type="'.e($type).'" name="'.e($name).'" value="'.e($value).'" '.$attrs.'></label>';}
function selectField(string $label,string $name,array $options,string $selected=''):string{$s='<label>'.e($label).'<select name="'.e($name).'">';foreach($options as $v)$s.='<option'.($v===$selected?' selected':'').'>'.e($v).'</option>';return $s.'</select></label>';}
function stageTag(string $s):string{return '<span class="stage '.e($s).'">'.e(stageName($s)).'</span>';}
function head(string $title,string $desc='',string $action=''):void{echo '<div class="pagehead"><div><h1>'.e($title).'</h1>'.($desc !== '' ? '<p>'.e($desc).'</p>' : '').'</div>'.$action.'</div>';}
function userName(?int $id):string{global $D;return $id?($D['users'][$id]['company']??'Пользователь'):'Не назначен';}
function selectProject():?array{global $P,$U; $id=(int)($_GET['id']??0);$p=null;foreach($P as $x)if($x['id']===$id)$p=$x;if(!$id&&$P)$p=$P[0];echo '<div class="sheet"><form method="get" class="selectproject"><label for="pr">Проект</label><select name="id" id="pr" data-project><option value="0">Выберите проект</option>';foreach($P as $x)echo '<option value="'.$x['id'].'"'.($p&&$p['id']===$x['id']?' selected':'').'>#'.$x['id'].', '.e($x['title']).'</option>';echo '</select><button class="btn ghost mini">Открыть</button>';if($p&&canSee($p,$U))echo ' '.linkbtn(projectLink($p['id']),'Карточка','ghost');echo '</form></div>';if(!$p)echo '<div class="sheet"><p>Нет доступного проекта.</p>'.linkbtn('crm.php','К списку проектов','ghost').'</div>';return $p;}
function metrics(array $P):void{$m=[['Всего проектов',count($P),'В вашей зоне доступа'],['Активные пилоты',count(array_filter($P,fn($p)=>in_array($p['stage'],['pilot','review','rejected']))),'Пилоты и приёмка'],['Принято',count(array_filter($P,fn($p)=>$p['stage']==='accepted')),'Подтверждённые демо-кейсы'],['Объём заявок',money(array_sum(array_column($P,'budget'))),'Условный бюджет']];echo '<div class="metricgrid">';foreach($m as [$a,$b,$c])echo '<div class="metric"><small>'.e($a).'</small><strong>'.e($b).'</strong><span>'.e($c).'</span></div>';echo '</div>';}
function projectTable(array $rows):void{echo '<div class="tablewrap"><table><thead><tr><th>Проект</th><th>Этап</th><th>Исполнитель</th><th>Бюджет</th></tr></thead><tbody>';foreach($rows as $p)echo '<tr><td><a href="'.projectLink($p['id']).'">'.e($p['title']).'</a><br><span class="muted">#'.$p['id'].', '.e($p['industry']).'</span></td><td>'.stageTag($p['stage']).'</td><td>'.e(userName($p['executor'])).'</td><td>'.($p['budget']===null?'Уточняется':money($p['budget'])).'</td></tr>';if(!$rows)echo '<tr><td colspan="4">Нет проектов</td></tr>';echo '</tbody></table></div>';}
if(!in_array($page,['index','login','diagnosis'])&&!$U){flash('Войдите, чтобы открыть рабочее пространство.');go('login.php');}if($page==='login'&&$U)go('dashboard.php');
if ($page === 'project' && !in_array((int)($_GET['id'] ?? 0), array_column($P, 'id'), true)) {
    http_response_code(404);
}

header('Content-Type: text/html; charset=UTF-8');
header('X-Content-Type-Options: nosniff');
header('Referrer-Policy: same-origin');
header('Cache-Control: no-store');

$portalFlash = $_SESSION['flash'] ?? null;
unset($_SESSION['flash']);
ob_start();
?>
<?php if($page==='crm'){head('CRM','', $U['role']==='business'?linkbtn('diagnosis.php','Новая заявка'):'');metrics($P);$q=trim((string)($_GET['q']??''));$filter=(string)($_GET['stage']??'');$rows=array_values(array_filter($P,fn($p)=>(!$filter||$p['stage']===$filter)&&(!$q||preg_match('/'.preg_quote($q,'/').'/iu',$p['title'].' '.$p['industry'].' '.$p['id'])===1)));?>
<div class="sheet"><form class="filters" method="get"><input name="q" placeholder="Поиск по названию, отрасли, номеру" value="<?=e($q)?>"><select name="stage"><option value="">Все этапы</option><?php foreach($stages as $s):?><option value="<?=$s?>" <?=$filter===$s?'selected':''?>><?=e(stageName($s))?></option><?php endforeach;?></select><button class="btn">Фильтр</button><a class="btn ghost" href="crm.php">Сбросить</a></form><h2>Воронка проектов</h2><div class="board"><?php foreach($stages as $s):$lane=array_filter($rows,fn($p)=>$p['stage']===$s);?><div class="lane"><div class="lanehead"><span><?=e(stageName($s))?></span><span><?=count($lane)?></span></div><?php foreach($lane as $p):?><a class="deal" href="<?=projectLink($p['id'])?>"><small>#<?=$p['id']?>, <?=e($p['industry'])?></small><strong><?=e($p['title'])?></strong><small><?=e(userName($p['executor']))?></small><b><?=($p['budget']===null?'Уточняется':money($p['budget']))?></b></a><?php endforeach;if(!$lane):?><div class="muted">Нет заявок</div><?php endif;?></div><?php endforeach;?></div></div><div class="sheet"><h2>Реестр заявок</h2><?php projectTable($rows);?></div>
<?php }elseif($page==='project'){$id=(int)($_GET['id']??0);$p=null;foreach($P as $x)if($x['id']===$id)$p=$x;if(!$p){head('Проект недоступен','У вас нет доступа к этой карточке или проект не существует.');echo linkbtn('crm.php','К CRM');}else{head($p['title'], '#'.$p['id'].', '.$p['industry'].', '.$p['date'],linkbtn('crm.php','Все проекты','ghost'));$ret=projectLink($id);adProjectPassportCard($p,$U);?><div class="sheet"><div class="steps"><?php foreach($stages as $s):?><span class="<?=$s===$p['stage']?'now':''?>"><?=e(stageName($s))?></span><?php endforeach;?></div><div class="twocol"><div><h2>Задача бизнеса</h2><p><?=e($p['description'])?></p><p><b>Проблема:</b> <?=e($p['problem'])?></p><p><b>Заказчик:</b> <?=e(userName($p['owner']))?></p><p><b>Исполнитель:</b> <?=e(userName($p['executor']))?></p><div class="stat"><div><strong><?=e($p['baseline']??'Уточнить')?></strong><small>исходный KPI</small></div><div><strong><?=e($p['target']??'Уточнить')?></strong><small>целевой KPI</small></div><div><strong><?=($p['budget']===null?'Уточняется':money($p['budget']))?></strong><small>бюджет</small></div></div><p class="muted">Единица: <?=e($p['unit'])?></p></div><div class="panel"><h3>Следующий этап</h3><?=stageTag($p['stage'])?><p><?php $msg=['new'=>'Подберите исполнителя.','matched'=>'Согласуйте пилот и условный бюджет.','pilot'=>'Исполнитель передаёт фактический KPI.','review'=>'Заказчик принимает результат или отправляет на доработку.','accepted'=>'Пилот принят. Кейс включён в репутацию.','rejected'=>'Исполнитель передаёт повторное измерение.'];echo e($msg[$p['stage']]);?></p><?=linkbtn((in_array($p['stage'],['new','matched'])&&$p['stage']==='new'?'match':'pilot').'.php?id='.$id,'Открыть этап')?> <div style="margin-top:9px"><?=linkbtn('learn.php?id='.$id,'Учебный маршрут','ghost')?> <?=linkbtn('talent.php?id='.$id,'Микропроект','ghost')?></div></div></div></div><div class="twocol"><section class="sheet"><h2>Задачи и сроки</h2><?php foreach($p['tasks'] as $t):?><div class="taskline <?=$t['done']?'complete':''?>"><span><?=e($t['title'])?><br><small><?=e($t['due'])?>, <?=e($t['by'])?></small></span><?=actionBtn('toggleTask',$ret,$id,$t['done']?'Возобновить':'Готово','ghost',['tid'=>$t['id']])?></div><?php endforeach;?><?=formStart('task',$ret,$id)?><?=field('Название задачи','task')?><?=field('Срок','due',date('Y-m-d'),'date')?><button class="btn ghost">Добавить задачу</button></form></section><section class="sheet"><h2>История и комментарии</h2><?php foreach(array_reverse($p['history']) as $h):?><div class="event"><small><?=e(substr($h['at'],0,16))?>, <?=e($h['by'])?></small><p><?=e($h['text'])?></p></div><?php endforeach;?><?=formStart('note',$ret,$id)?><label>Комментарий<textarea name="note" required maxlength="1000"></textarea></label><button class="btn ghost">Добавить запись</button></form></section></div><?php }
}elseif($page==='match'){adTrustView();
}elseif($page==='pilot'&&!adLegacyPilot($P)){adTrialView();
}elseif($page==='pilot'){head('Пилот');$p=selectProject();if($p){$id=$p['id'];$ret='pilot.php?id='.$id;$pilot=$p['pilot'];?><div class="notice">Демо-пилот без реальных платежей.</div><div class="sheet narrow"><h2><?=e($p['title'])?></h2><?=stageTag($p['stage'])?><p>Исполнитель: <?=e(userName($p['executor']))?></p><?php if(!$pilot&&$p['stage']==='matched'&&canBusiness($p,$U)):?><?=formStart('start',$ret,$id)?><?=field('Условный бюджет, ₽','budget',(string)$p['budget'],'number','required min="1" step="1"')?><?=field('Длительность, дней','days','14','number','required min="1" max="90" step="1"')?><p>Целевой KPI: <?=e($p['target'])?> <?=e($p['unit'])?></p><button class="btn gold">Согласовать пилот</button></form><?php elseif(!$pilot):?><p>Пилот ещё не согласован.</p><?=linkbtn('match.php?id='.$id,'К подбору','ghost')?><?php else:?><div class="stat"><div><strong><?=money($pilot['budget'])?></strong><small>условное эскроу</small></div><div><strong><?=e($pilot['days'])?></strong><small>дней</small></div><div><strong><?=e($pilot['target'])?></strong><small>целевой KPI</small></div></div><p>Фактический KPI: <b><?=e($pilot['actual']??'Не передан')?></b></p><?php if(canIT($p,$U)&&in_array($p['stage'],['pilot','rejected'])):?><?=formStart('measure',$ret,$id)?><?=field('Фактический KPI','actual',(string)($pilot['actual']??$pilot['target']),'number','required min="0" step="0.01"')?><button class="btn gold">Отправить на приёмку</button></form><?php endif;if(canBusiness($p,$U)&&$p['stage']==='review'):?><p><?=$pilot['actual']<=$pilot['target']?'Целевой KPI достигнут.':'Целевой KPI не достигнут.'?></p><div class="actions"><?php if($pilot['actual']<=$pilot['target'])echo actionBtn('accept',$ret,$id,'Принять результат');echo actionBtn('reject',$ret,$id,'На доработку','ghost');?></div><?php endif;endif;?></div><?=linkbtn(projectLink($id),'История пилота','ghost')?><?php }
}elseif($page==='learn'){adAcademyView();
}elseif($page==='talent'){head('Молодые специалисты');$p=selectProject();if($p){$id=$p['id'];$ret='talent.php?id='.$id;$edit=canIT($p,$U)||$U['role']==='operator';?><div class="twocol"><div class="sheet"><h2>Микропроект</h2><p>Наставник: <b><?=$p['mentor']?'Условно подключён':'Не подключён'?></b></p><?php if($edit)echo actionBtn('mentor',$ret,$id,$p['mentor']?'Отключить':'Подключить демо-наставника','ghost');?><div class="progress"><i style="width:<?=count($p['micro'])/3*100?>%"></i></div><?php foreach(['brief'=>'Разобрать постановку задачи','data'=>'Подготовить тестовые данные','report'=>'Оформить измеримый результат'] as $k=>$v):$done=in_array($k,$p['micro']);?><div class="taskline <?=$done?'complete':''?>"><span><?=e($v)?></span><?php if($edit)echo actionBtn('micro',$ret,$id,$done?'Возобновить':'Выполнено','ghost',['key'=>$k]);else echo $done?'Готово':'Не готово';?></div><?php endforeach;?></div><div class="sheet"><h2>Подтверждённые результаты</h2><p>Исполнитель: <?=e(userName($p['executor']))?></p><div class="metric"><small>Принятые пилоты исполнителя</small><strong><?=$p['executor']?acceptedCount($D,$p['executor']):0?></strong></div><?=linkbtn('pilot.php?id='.$id,'Перейти к пилоту','ghost')?></div></div><?php }
}elseif($page==='funnel'){adHubView();
}elseif($page==='profile'){head('Мой профиль');?><div class="twocol"><section class="sheet"><h2>Настройки кабинета</h2><?=formStart('profile','profile.php')?><?=field('Имя','name',$U['name'])?><?=field('Организация','company',$U['company'])?><label>Компетенции / должность<textarea name="skills" maxlength="200"><?=e($U['skills'])?></textarea></label><p class="muted">Почта: <?=e($U['email'])?>, Роль: <?=e(roleName($U['role']))?></p><button class="btn gold">Сохранить профиль</button></form></section><section class="sheet"><h2>Результаты</h2><?php metrics($P);?></section></div><?php }?>

<?php
$portalContent = trim(ob_get_clean());
$portalUser = $U ? [
    'name' => $U['name'],
    'company' => $U['company'],
    'role' => $U['role'],
    'label' => roleName($U['role']),
] : null;
$portalData = [
    'page' => $page,
    'pages' => $pages,
    'icons' => $icons,
    'modules' => $modules,
    'user' => $portalUser,
    'csrf' => $_SESSION['csrf'],
    'flash' => $portalFlash,
    'content' => $portalContent,
];
if ($page === 'diagnosis') $portalData['diagnostic'] = adDiagnosticPage($D);
if ($page === 'dashboard') {
    $portalData['dashboard'] = [
        'total' => count($P),
        'active' => count(array_filter($P, fn($p) => in_array($p['stage'], ['pilot', 'review', 'rejected'], true))),
        'accepted' => count(array_filter($P, fn($p) => $p['stage'] === 'accepted')),
        'budget' => array_sum(array_column($P, 'budget')),
        'projects' => array_map(fn($p) => [
            'id' => $p['id'], 'title' => $p['title'], 'industry' => $p['industry'],
            'stage' => $p['stage'], 'stageLabel' => stageName($p['stage']), 'budget' => $p['budget'],
        ], array_slice(array_reverse($P), 0, 5)),
    ];
}
$assetVersion = is_file(__DIR__.'/assets/app/portal.js') ? (string)filemtime(__DIR__.'/assets/app/portal.js') : '1';
$serialized = json_encode($portalData, JSON_UNESCAPED_UNICODE | JSON_HEX_TAG | JSON_INVALID_UTF8_SUBSTITUTE | JSON_THROW_ON_ERROR);
?>
<!doctype html>
<html lang="ru">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="theme-color" content="#0c0c0e">
    <title><?=e($pages[$page])?> | BizIT</title>
    <link rel="stylesheet" href="assets/app/portal.css?v=<?=e($assetVersion)?>">
</head>
<body>
    <div id="portal-root"></div>
    <noscript>Для работы портала включите JavaScript.</noscript>
    <script type="application/json" id="portal-data"><?=$serialized?></script>
    <script type="module" src="assets/app/portal.js?v=<?=e($assetVersion)?>"></script>
</body>
</html>
